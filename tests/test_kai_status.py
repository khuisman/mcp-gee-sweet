"""Tests for scripts/kai_status.py (#1195).

The script lives outside the mcp_gee_sweet package, so it's loaded here via
importlib rather than a normal import (same pattern as test_gen_tool_docs.py).
Mostly the pure classifiers are tested; most sections are thin `gh`/`git`/`uv`
wrappers around them. Sections that take their fetch as a parameter
(Community intake, Sessions) are tested with a stub in its place.
"""

import importlib.util
import json
import os
import re
from datetime import UTC, datetime
from pathlib import Path

import pytest

_SCRIPT_PATH = Path(__file__).resolve().parent.parent / "scripts" / "kai_status.py"
_spec = importlib.util.spec_from_file_location("kai_status", _SCRIPT_PATH)
assert _spec is not None and _spec.loader is not None
kai_status = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(kai_status)


class TestFixStatus:
    def test_fixed_on_develop_when_locked_at_highest_fix(self):
        """An alert stays open after its fix merges until Dependabot's next
        scan (#1155, #1182, 2026-10-23), so the lockfile decides, not the
        alert's state."""
        status = kai_status.fix_status("4.2.1", ["4.2.1"], [(1193, "4.2.1")])
        assert status.startswith("fixed on develop")

    def test_fixed_on_develop_when_locked_above_fix(self):
        assert kai_status.fix_status("21.14.10", ["21.14.13"], []).startswith("fixed on develop")

    def test_every_locked_version_must_clear_the_fix(self):
        """uv.lock can pin one package at two versions under different
        markers; the lower one is still vulnerable."""
        status = kai_status.fix_status("2.0", ["1.9", "2.1"], [])
        assert status.startswith("no fix")

    def test_open_pr_reaching_the_fix(self):
        status = kai_status.fix_status("21.14.13", ["21.14.9"], [(1192, "21.14.13")])
        assert status == "open Dependabot PR #1192 (-> 21.14.13)"

    def test_open_pr_short_of_highest_fix_does_not_count(self):
        status = kai_status.fix_status("21.14.13", ["21.14.9"], [(1190, "21.14.10")])
        assert status.startswith("no fix")

    def test_versions_compare_numerically_not_lexically(self):
        """'21.14.9' sorts after '21.14.13' as a string."""
        assert kai_status.fix_status("21.14.13", ["21.14.9"], []).startswith("no fix")

    def test_no_patched_version(self):
        assert kai_status.fix_status(None, ["1.0"], [(5, "9.9")]).startswith("no fix (no patched")

    def test_package_missing_from_lock(self):
        assert "not in uv.lock" in kai_status.fix_status("1.0", [], [])


class TestUserReach:
    def test_dev_only(self):
        tree = (
            "filelock v3.29.0\n"
            "├── python-discovery v1.6.1\n"
            "│   └── virtualenv v21.14.9\n"
            "│       └── pre-commit v4.6.2\n"
            "│           └── mcp-gee-sweet (group: dev)\n"
            "└── virtualenv v21.14.9 (*)\n"
        )
        assert kai_status.user_reach(tree) == "dev-only (group: dev)"

    def test_runtime_path_ships_even_if_a_dev_path_exists(self):
        tree = (
            "certifi v2026.1.1\n"
            "├── httplib2 v0.31.0\n"
            "│   └── mcp-gee-sweet\n"
            "└── requests v2.32.0\n"
            "    └── mkdocs v1.6.1\n"
            "        └── mcp-gee-sweet (group: dev)\n"
        )
        assert kai_status.user_reach(tree) == "ships to users"

    def test_direct_runtime_dependency_with_version_suffix(self):
        tree = "pillow v12.0.0\n└── mcp-gee-sweet v0.9.4\n"
        assert kai_status.user_reach(tree) == "ships to users"

    def test_extra(self):
        tree = "foo v1.0\n└── mcp-gee-sweet (extra: gmail)\n"
        assert kai_status.user_reach(tree) == "ships with extra(s): gmail"

    def test_not_reached(self):
        assert kai_status.user_reach("") == "not reached from this project"


class TestDependabotPrTarget:
    def test_single_package_bump(self):
        title = "chore(deps): bump filelock from 3.29.0 to 4.2.1"
        assert kai_status.dependabot_pr_target(title) == ("filelock", "4.2.1")

    def test_grouped_bump_names_no_package(self):
        title = "chore(deps): bump the pip group across 1 directory with 3 updates"
        assert kai_status.dependabot_pr_target(title) is None


class TestLockedVersions:
    def test_skips_editable_project_and_collects_split_pins(self):
        lock = (
            "version = 1\n"
            '[[package]]\nname = "mcp-gee-sweet"\nsource = { editable = "." }\n'
            '[[package]]\nname = "Foo"\nversion = "1.0"\n'
            '[[package]]\nname = "foo"\nversion = "2.0"\n'
        )
        assert kai_status.locked_versions(lock) == {"foo": ["1.0", "2.0"]}


class TestContributorsAndBranches:
    def test_maintainers_and_bots_are_not_outside(self):
        assert not kai_status.is_outside_contributor({"login": "kh-kev", "is_bot": False})
        assert not kai_status.is_outside_contributor({"login": "app/dependabot", "is_bot": True})
        assert kai_status.is_outside_contributor({"login": "someone", "is_bot": False})

    def test_branch_owner_ignores_type_prefix(self):
        assert kai_status.branch_owner("fix/ash/issue-1129") == "ash"
        assert kai_status.branch_owner("docs/amy/issue-590") == "amy"
        assert kai_status.branch_owner("team/ash") is None
        assert kai_status.branch_owner("fix/loose-list-item-bullets-1111") is None


class TestExpectedLintAndTestNames:
    def test_expected_names_come_from_ci_yml(self):
        names = kai_status.expected_lint_and_test_names()
        assert "Lint and test (Python 3.11)" in names
        assert "Lint and test (Windows, Python 3.13)" in names

    def test_matrix_names_expand_once_per_version(self, tmp_path):
        ci = tmp_path / "ci.yml"
        ci.write_text(
            "jobs:\n"
            "  test:\n"
            "    name: Lint and test (Python ${{ matrix.python-version }})\n"
            "    strategy:\n"
            "      matrix:\n"
            '        python-version: ["3.11", "3.13"]\n'
            "  windows:\n"
            "    name: Lint and test (Windows, Python 3.13)\n"
            "  codeql:\n"
            "    name: CodeQL\n"
        )
        assert kai_status.expected_lint_and_test_names(ci) == [
            "Lint and test (Python 3.11)",
            "Lint and test (Python 3.13)",
            "Lint and test (Windows, Python 3.13)",
        ]

    def test_an_unreadable_ci_yml_yields_no_expected_names(self, tmp_path):
        assert kai_status.expected_lint_and_test_names(tmp_path / "missing.yml") == []

    def test_unquoted_versions_do_not_crash_the_expansion(self, tmp_path):
        """#1904: YAML loads unquoted versions as floats, and the old
        `str.replace` raised a TypeError that took out the whole section."""
        ci = tmp_path / "ci.yml"
        ci.write_text(
            "jobs:\n"
            "  test:\n"
            "    name: Lint and test (Python ${{ matrix.python-version }})\n"
            "    strategy:\n"
            "      matrix:\n"
            "        python-version: [3.1, 3.13]\n"
        )
        assert kai_status.expected_lint_and_test_names(ci) == [
            "Lint and test (Python 3.1)",
            "Lint and test (Python 3.13)",
        ]

    def test_a_template_without_spaces_is_expanded(self, tmp_path):
        """#1904: `${{matrix.python-version}}` never matched the one-space
        spelling, so every PR read permanent false ABSENT lines."""
        ci = tmp_path / "ci.yml"
        ci.write_text(
            "jobs:\n"
            "  test:\n"
            "    name: Lint and test (Python ${{matrix.python-version}})\n"
            "    strategy:\n"
            "      matrix:\n"
            '        python-version: ["3.11"]\n'
        )
        assert kai_status.expected_lint_and_test_names(ci) == ["Lint and test (Python 3.11)"]

    def test_include_adds_and_a_single_key_exclude_drops_versions(self, tmp_path):
        """#1904: versions added through `include` weren't counted, so a
        missing job from one read as green."""
        ci = tmp_path / "ci.yml"
        ci.write_text(
            "jobs:\n"
            "  test:\n"
            "    name: Lint and test (Python ${{ matrix.python-version }})\n"
            "    strategy:\n"
            "      matrix:\n"
            '        python-version: ["3.11"]\n'
            "        exclude:\n"
            '          - python-version: "3.11"\n'
            "        include:\n"
            '          - python-version: "3.12"\n'
            '          - python-version: "3.13"\n'
            "            os: windows-latest\n"
        )
        assert kai_status.expected_lint_and_test_names(ci) == [
            "Lint and test (Python 3.12)",
            "Lint and test (Python 3.13)",
        ]

    def test_an_include_survives_an_exclude_of_the_same_version(self):
        """#1934: GitHub applies `exclude` to the base matrix, then adds
        `include`, so a missing 3.12 job must not read as green."""
        text = (
            "jobs:\n"
            "  test:\n"
            "    name: Lint and test (Python ${{ matrix.python-version }})\n"
            "    strategy:\n"
            "      matrix:\n"
            '        python-version: ["3.11"]\n'
            "        include:\n"
            '          - python-version: "3.12"\n'
            "        exclude:\n"
            '          - python-version: "3.12"\n'
        )
        assert kai_status.expected_lint_and_test_names(text=text) == [
            "Lint and test (Python 3.11)",
            "Lint and test (Python 3.12)",
        ]

    def test_every_spelling_of_the_version_template_expands(self):
        """#1934: GitHub's contexts are case-insensitive and take brackets."""
        for template in (
            "${{ matrix.Python-Version }}",
            "${{ MATRIX.python-version }}",
            "${{ matrix['python-version'] }}",
            "${{matrix[ 'python-version' ]}}",
        ):
            text = (
                "jobs:\n"
                "  test:\n"
                f'    name: "Lint and test (Python {template})"\n'
                "    strategy:\n"
                "      matrix:\n"
                '        python-version: ["3.11"]\n'
            )
            assert kai_status.expected_lint_and_test_names(text=text) == [
                "Lint and test (Python 3.11)"
            ], template

    def test_a_multi_key_exclude_keeps_the_version(self, tmp_path):
        """#1904: an exclude naming more keys pins a combination, not the
        version, so the expected name stays."""
        ci = tmp_path / "ci.yml"
        ci.write_text(
            "jobs:\n"
            "  test:\n"
            "    name: Lint and test (Python ${{ matrix.python-version }})\n"
            "    strategy:\n"
            "      matrix:\n"
            '        python-version: ["3.11", "3.12"]\n'
            "        exclude:\n"
            '          - python-version: "3.11"\n'
            "            os: windows-latest\n"
        )
        assert kai_status.expected_lint_and_test_names(ci) == [
            "Lint and test (Python 3.11)",
            "Lint and test (Python 3.12)",
        ]

    def test_a_name_still_holding_an_unresolved_template_is_kept_as_written(self, tmp_path):
        """#1934: dropping it hid a job that never ran. `summarize_checks`
        reports it as unchecked, not ABSENT (#1904)."""
        ci = tmp_path / "ci.yml"
        ci.write_text(
            "jobs:\n"
            "  test:\n"
            "    name: Lint and test (${{ matrix.os }} Python)\n"
            "    strategy:\n"
            "      matrix:\n"
            '        os: ["ubuntu-latest"]\n'
            "  windows:\n"
            "    name: Lint and test (Windows, Python 3.13)\n"
        )
        assert kai_status.expected_lint_and_test_names(ci) == [
            "Lint and test (${{ matrix.os }} Python)",
            "Lint and test (Windows, Python 3.13)",
        ]

    def test_non_scalar_versions_are_skipped_without_crashing(self, tmp_path):
        ci = tmp_path / "ci.yml"
        ci.write_text(
            "jobs:\n"
            "  test:\n"
            "    name: Lint and test (Python ${{ matrix.python-version }})\n"
            "    strategy:\n"
            "      matrix:\n"
            '        python-version: ["3.11", null, true, {key: val}]\n'
        )
        assert kai_status.expected_lint_and_test_names(ci) == ["Lint and test (Python 3.11)"]


_CI_TWO = (
    "jobs:\n"
    "  test:\n"
    "    name: Lint and test (Python ${{ matrix.python-version }})\n"
    "    strategy:\n"
    "      matrix:\n"
    '        python-version: ["3.11", "3.12"]\n'
)
_CI_THREE = _CI_TWO.replace('"3.11", "3.12"', '"3.11", "3.12", "3.16"')


class TestExpectedNamesForPr:
    """#1903: each PR is checked against the ci.yml its CI run used: the merge
    ref's, else the head's, else origin/develop's, never the working tree's."""

    def test_text_is_parsed_instead_of_a_path(self, tmp_path):
        assert kai_status.expected_lint_and_test_names(tmp_path / "missing.yml", text=_CI_TWO) == [
            "Lint and test (Python 3.11)",
            "Lint and test (Python 3.12)",
        ]

    def test_the_merge_ref_wins_over_the_head(self):
        # develop dropped 3.16 after the PR branched: the run on the merge
        # commit has no 3.16 job, so none is expected.
        reads = {"refs/pull/7/merge": _CI_TWO, "head": _CI_THREE}
        names = kai_status.expected_names_for_pr(7, "head", {}, reads.get)
        assert "Lint and test (Python 3.16)" not in names

    def test_a_version_develop_added_is_expected(self):
        reads = {"refs/pull/7/merge": _CI_THREE, "head": _CI_TWO}
        names = kai_status.expected_names_for_pr(7, "head", {}, reads.get)
        assert "Lint and test (Python 3.16)" in names

    def test_no_merge_ref_falls_back_to_the_head(self):
        # A PR with conflicts has no merge ref.
        reads = {"head": _CI_THREE, "origin/develop": _CI_TWO}
        names = kai_status.expected_names_for_pr(7, "head", {}, reads.get)
        assert "Lint and test (Python 3.16)" in names

    def test_nothing_on_the_pr_falls_back_to_develop(self):
        reads = {"origin/develop": _CI_THREE}
        names = kai_status.expected_names_for_pr(7, "gone", {}, reads.get)
        assert "Lint and test (Python 3.16)" in names

    def test_a_copy_that_fails_to_parse_falls_back(self):
        # Deep nesting: RecursionError in yaml.safe_load, not a YAMLError.
        reads = {"refs/pull/7/merge": "[" * 5000 + "]" * 5000, "origin/develop": _CI_THREE}
        names = kai_status.expected_names_for_pr(7, "gone", {}, reads.get)
        assert "Lint and test (Python 3.16)" in names

    @pytest.mark.parametrize(
        "oversized",
        [
            pytest.param("#" * kai_status.CI_YML_MAX_CHARS + "\njobs: {}\n", id="file"),
            pytest.param(
                "jobs:\n  test:\n    name: Lint and test ${{ matrix.python-version }}\n"
                "    strategy:\n      matrix:\n        python-version: "
                f"{list(range(kai_status.CI_NAMES_MAX + 1))}\n",
                id="matrix",
            ),
            pytest.param(
                "jobs:\n"
                + "".join(
                    f"  j{i}:\n    name: Lint and test {i}\n"
                    for i in range(kai_status.CI_NAMES_MAX + 1)
                ),
                id="jobs",
            ),
            pytest.param(
                f"jobs:\n  test:\n    name: Lint and test {'x' * kai_status.CI_NAME_MAX_CHARS}\n",
                id="name",
            ),
            pytest.param(
                "jobs:\n  test:\n    name: Lint and test ${{ matrix.python-version }}\n"
                "    strategy:\n      matrix:\n        python-version: "
                f"['{'9' * (kai_status.CI_NAME_MAX_CHARS + 1)}']\n",
                id="version",
            ),
            pytest.param(
                # Both within reach of the size and job caps, and gigabytes
                # once expanded: the template repeats, and so does the version.
                "jobs:\n  test:\n    name: Lint and test "
                + "${{matrix.python-version}}" * 700
                + "\n    strategy:\n      matrix:\n        python-version: [&v "
                + "9" * 20_000
                + "a"
                + ", *v" * 254
                + "]\n",
                id="repeated-template-and-alias",
            ),
            pytest.param(
                "jobs:\n  test:\n    name: Lint and test ${{ matrix.python-version }}\n"
                "    strategy:\n      matrix:\n        python-version: ['3.11']\n"
                f"        exclude: [&e {{python-version: '3.12'}}{', *e' * kai_status.CI_NAMES_MAX}]\n",
                id="exclude",
            ),
            pytest.param(
                # Each line doubles the work of flattening the one before.
                "a0: &a0 {k: 1}\n"
                + "".join(f"a{i}: &a{i} {{<<: [*a{i - 1}, *a{i - 1}]}}\n" for i in range(1, 60))
                + "jobs: {}\n",
                id="merge-keys",
            ),
        ],
    )
    def test_an_oversized_copy_falls_back(self, oversized):
        reads = {"refs/pull/7/merge": oversized, "origin/develop": _CI_THREE}
        names = kai_status.expected_names_for_pr(7, "gone", {}, reads.get)
        assert names == kai_status.expected_lint_and_test_names(text=_CI_THREE)

    def test_a_copy_that_fails_to_read_falls_back(self):
        # A non-UTF-8 byte: run() decodes strictly, so the read itself raises.
        def read(ref: str) -> str | None:
            if ref == "origin/develop":
                return _CI_THREE
            return b"\xff".decode("utf-8")

        names = kai_status.expected_names_for_pr(7, "head", {}, read)
        assert "Lint and test (Python 3.16)" in names

    def test_every_copy_failing_yields_no_names(self):
        def read(ref: str) -> str | None:
            return b"\xff".decode("utf-8")

        assert kai_status.expected_names_for_pr(7, "head", {}, read) == []

    def test_no_readable_copy_yields_no_names(self):
        # Not the working tree's copy: an empty list keeps the prefix verdict.
        assert kai_status.expected_names_for_pr(7, "gone", {}, {}.get) == []

    def test_each_pr_is_read_once(self):
        calls: list[str] = []

        def read(ref: str) -> str | None:
            calls.append(ref)
            return _CI_TWO

        cache: dict[str, list[str]] = {}
        for _ in range(3):
            kai_status.expected_names_for_pr(7, "abc", cache, read)
        assert calls == ["refs/pull/7/merge"]

    def test_ci_yml_at_reads_a_local_commit(self):
        text = kai_status.ci_yml_at("HEAD")
        assert text is not None and "Lint and test" in text

    def test_section_prs_checks_each_pr_against_its_own_copy(self):
        merges = {"refs/pull/1/merge": _CI_TWO, "refs/pull/2/merge": _CI_THREE}
        cache: dict[str, list[str]] = {}

        def expected_for(number, sha):
            return kai_status.expected_names_for_pr(number, sha, cache, merges.get)

        rollup = [
            {"name": "Lint and test (Python 3.11)", "conclusion": "SUCCESS"},
            {"name": "Lint and test (Python 3.12)", "conclusion": "SUCCESS"},
        ]
        pr = {"author": {"login": "x"}, "headRefName": "b", "title": "t", "labels": []}
        lines = kai_status.section_prs(
            [
                {**pr, "number": 1, "headRefOid": "a", "statusCheckRollup": rollup},
                {**pr, "number": 2, "headRefOid": "b", "statusCheckRollup": rollup},
            ],
            expected_for,
        )
        assert "ABSENT" not in lines[0]
        assert "Lint and test ABSENT: Lint and test (Python 3.16)" in lines[1]


class TestUntrustedCiYmlShapes:
    """#1903: a PR's ci.yml is untrusted, so an unexpected YAML shape is
    skipped, never raised (that blanked the whole Open PRs section)."""

    def test_a_fromjson_matrix_leaves_the_name_unexpanded(self):
        text = (
            "jobs:\n"
            "  test:\n"
            "    name: Lint and test (Python ${{ matrix.python-version }})\n"
            "    strategy:\n"
            "      matrix: ${{ fromJSON(needs.setup.outputs.matrix) }}\n"
            "  windows:\n"
            "    name: Lint and test (Windows, Python 3.13)\n"
        )
        assert kai_status.expected_lint_and_test_names(text=text) == [
            "Lint and test (Python ${{ matrix.python-version }})",
            "Lint and test (Windows, Python 3.13)",
        ]

    def test_an_empty_jobs_key_yields_nothing(self):
        assert kai_status.expected_lint_and_test_names(text="jobs:\n") == []

    def test_a_bare_string_job_is_skipped(self):
        text = "jobs:\n  test: just a string\n  other:\n    name: Lint and test (Linux)\n"
        assert kai_status.expected_lint_and_test_names(text=text) == ["Lint and test (Linux)"]

    def test_a_non_list_include_or_exclude_is_ignored(self):
        for key in ("include", "exclude"):
            text = (
                "jobs:\n"
                "  test:\n"
                "    name: Lint and test (Python ${{ matrix.python-version }})\n"
                "    strategy:\n"
                "      matrix:\n"
                '        python-version: ["3.11"]\n'
                f"        {key}: 1\n"
            )
            assert kai_status.expected_lint_and_test_names(text=text) == [
                "Lint and test (Python 3.11)"
            ]

    def test_a_backslash_in_a_version_is_text(self):
        text = (
            "jobs:\n"
            "  test:\n"
            "    name: Lint and test (Python ${{ matrix.python-version }})\n"
            "    strategy:\n"
            "      matrix:\n"
            "        python-version: ['3\\1']\n"
        )
        assert kai_status.expected_lint_and_test_names(text=text) == ["Lint and test (Python 3\\1)"]

    def test_a_deeply_nested_file_yields_no_names(self):
        text = "[" * 5000 + "]" * 5000
        assert kai_status.expected_lint_and_test_names(text=text) == []

    def test_any_other_failure_yields_no_names(self, monkeypatch):
        def boom(workflow):
            raise RuntimeError("unforeseen shape")

        monkeypatch.setattr(kai_status, "_lint_and_test_names", boom)
        assert kai_status.expected_lint_and_test_names(text=_CI_TWO) == []

    def test_a_non_mapping_workflow_and_a_non_string_name_are_skipped(self):
        assert kai_status.expected_lint_and_test_names(text="- a list\n") == []
        text = "jobs:\n  test:\n    name: [Lint and test]\n    strategy: nope\n"
        assert kai_status.expected_lint_and_test_names(text=text) == []


class TestSummarizeChecks:
    def test_flags_absent_lint_and_test(self):
        """merge-pr.md step 2: a rollup with no failures can still mean the
        suite never ran — every expected name is flagged (#1880)."""
        rollup = [{"name": "CodeQL", "conclusion": "SUCCESS"}]
        summary = kai_status.summarize_checks(rollup)
        for name in kai_status.expected_lint_and_test_names():
            assert f"Lint and test ABSENT: {name}" in summary

    def test_one_missing_matrix_job_is_flagged_by_name(self):
        # #1880: with six `Lint and test` jobs, one GitHub left out of the
        # rollup once read as all green — a prefix match isn't enough.
        expected = kai_status.expected_lint_and_test_names()
        missing = next(n for n in expected if "Windows" not in n)
        rollup = [{"name": n, "conclusion": "SUCCESS"} for n in expected if n != missing]
        summary = kai_status.summarize_checks(rollup)
        assert f"Lint and test ABSENT: {missing}" in summary
        for n in expected:
            if n != missing:
                assert f"Lint and test ABSENT: {n}" not in summary

    def test_the_missing_windows_job_is_flagged_by_name(self):
        expected = kai_status.expected_lint_and_test_names()
        windows = [n for n in expected if "Windows" in n]
        assert windows, "ci.yml defines the Windows job"
        rollup = [{"name": n, "conclusion": "SUCCESS"} for n in expected if "Windows" not in n]
        summary = kai_status.summarize_checks(rollup)
        for n in windows:
            assert f"Lint and test ABSENT: {n}" in summary

    def test_counts_pending_and_success(self):
        rollup = [
            {"name": "Lint and test (Python 3.11)", "conclusion": "SUCCESS"},
            {"name": "Lint and test (Python 3.12)", "conclusion": "", "status": "IN_PROGRESS"},
        ]
        summary = kai_status.summarize_checks(rollup)
        assert summary.startswith("1 pending, 1 success")
        assert "Lint and test ABSENT: Lint and test (Python 3.11)" not in summary
        assert "Lint and test ABSENT: Lint and test (Python 3.12)" not in summary

    def test_an_unexpanded_name_is_unchecked_not_absent(self):
        name = "Lint and test (${{ matrix.os }})"
        rollup = [{"name": "Lint and test (Linux)", "conclusion": "SUCCESS"}]
        expected = ["Lint and test (Linux)", name]
        summary = kai_status.summarize_checks(rollup, expected=expected)
        assert summary == f"1 success; unchecked: {name}"

    def test_only_unexpanded_names_keep_the_prefix_verdict(self):
        name = "Lint and test (${{ matrix.os }})"
        lone = [{"name": "CodeQL", "conclusion": "SUCCESS"}]
        assert (
            kai_status.summarize_checks(lone, expected=[name])
            == f"1 success; Lint and test ABSENT; unchecked: {name}"
        )

    def test_a_name_cannot_forge_a_line_of_the_report(self):
        # The name comes from a PR's ci.yml, a fork's included.
        for name in ("Lint and test\nFLAG: x\x1b[2K", "Lint and test ${{ a }}\nFLAG: x"):
            summary = kai_status.summarize_checks([], expected=[name])
            assert "\n" not in summary and "\x1b" not in summary
            assert "Lint and test" in summary

    @pytest.mark.parametrize("template", ["", "${{ a }}"])
    def test_a_long_name_is_cut(self, template):
        name = f"Lint and test {template}" + "x" * 100_000
        summary = kai_status.summarize_checks([], expected=[name])
        assert "Lint and test " + template + "xxx" in summary
        assert len(summary) < 2 * kai_status.STATUS_TEXT_LIMIT

    @pytest.mark.parametrize(
        ("template", "label"), [("", "Lint and test ABSENT"), ("${{ a }}", "unchecked")]
    )
    def test_a_long_list_of_names_is_cut_and_counted(self, template, label):
        shown = kai_status.CI_NAMES_SHOWN
        names = [f"Lint and test {template}{i}" for i in range(shown + 1)]
        summary = kai_status.summarize_checks([], expected=names)
        assert names[shown - 1] in summary and names[shown] not in summary
        assert summary.endswith(f"; {label}: 1 more")
        assert "more" not in kai_status.summarize_checks([], expected=names[:shown])

    def test_no_expected_names_falls_back_to_the_prefix_verdict(self, tmp_path):
        # An unreadable ci.yml keeps the old verdict instead of guessing.
        assert kai_status.expected_lint_and_test_names(tmp_path / "missing.yml") == []
        rollup = [{"name": "Lint and test (Python 3.11)", "conclusion": "SUCCESS"}]
        assert kai_status.summarize_checks(rollup, expected=[]) == "1 success"
        lone = [{"name": "CodeQL", "conclusion": "SUCCESS"}]
        assert kai_status.summarize_checks(lone, expected=[]) == "1 success; Lint and test ABSENT"


def test_age_days():
    now = datetime(2026, 10, 24, 12, tzinfo=UTC)
    assert kai_status.age_days("2026-10-20T13:00:00Z", now) == 3


class TestPackageStatus:
    def test_unpatched_alert_does_not_hide_a_fix_for_the_others(self):
        """PR #1196 QA round 1: one alert with no patched version used to turn
        the whole package into "no fix", hiding a PR that closes the rest."""
        status = kai_status.package_status(["2.0", None, "1.5"], ["1.0"], [(7, "2.0")])
        assert status == (
            "open Dependabot PR #7 (-> 2.0); covers 2 of 3 alerts, 1 with no patched version"
        )

    def test_all_unpatched(self):
        assert kai_status.package_status([None, None], ["1.0"], []).startswith("no fix (no patched")

    def test_invalid_fix_version_is_treated_as_unpatched(self):
        """`max(fixes, key=Version)` used to raise InvalidVersion here."""
        status = kai_status.package_status(["not-a-version", "1.2"], ["1.2"], [])
        assert status.startswith("fixed on develop") and "1 with no patched version" in status


class TestCanonicalNames:
    def test_title_and_lock_names_meet_under_pep_503(self):
        """uv.lock stores normalized names; an alert or title spelling one with
        `_` or `.` must still match it."""
        assert kai_status.dependabot_pr_target("bump Typing_Extensions from 4.0 to 4.1") == (
            "typing-extensions",
            "4.1",
        )
        lock = '[[package]]\nname = "zope.interface"\nversion = "7.0"\n'
        assert kai_status.locked_versions(lock) == {"zope-interface": ["7.0"]}


class TestSoloOnlyConflict:
    def _issue(self, *labels):
        return {"labels": [{"name": lb} for lb in ("ready-for-development", *labels)]}

    def test_solo_only_alone_is_the_correct_state(self):
        assert not kai_status.solo_only_conflict([self._issue("solo-only")])

    def test_solo_only_alongside_another_ticket(self):
        assert kai_status.solo_only_conflict([self._issue("solo-only"), self._issue("lane-a")])

    def test_no_solo_only(self):
        assert not kai_status.solo_only_conflict([self._issue(), self._issue()])


class TestLaneState:
    """A `parked` PR doesn't hold its lane (#1250)."""

    def _pr(self, branch, *labels):
        return {"headRefName": branch, "labels": [{"name": lb} for lb in labels]}

    def test_idle_slot_no_pr(self):
        assert kai_status.lane_state("jay", "team/jay", []) == "free"

    def test_open_pr_holds_the_lane(self):
        pr = self._pr("fix/jay/issue-1116")
        assert kai_status.lane_state("jay", "team/jay", [pr]) == "busy"

    def test_parked_pr_with_slot_moved(self):
        pr = self._pr("fix/jay/issue-1116", "parked")
        assert kai_status.lane_state("jay", "team/jay", [pr]) == "free"

    def test_parked_pr_with_slot_still_on_its_branch(self):
        pr = self._pr("fix/jay/issue-1116", "parked")
        assert kai_status.lane_state("jay", "fix/jay/issue-1116", [pr]) == "free"

    def test_parked_pr_plus_an_active_one(self):
        prs = [self._pr("fix/jay/issue-1116", "parked"), self._pr("fix/jay/issue-1036")]
        assert kai_status.lane_state("jay", "fix/jay/issue-1036", prs) == "busy"

    def test_ticket_branch_before_its_pr_opens(self):
        pr = self._pr("fix/jay/issue-1116", "parked")
        assert kai_status.lane_state("jay", "feat/jay/issue-1036", [pr]) == "busy"

    def test_unknown_slot_is_busy(self):
        assert kai_status.lane_state("jay", None, []) == "busy"

    def test_retro_pr_does_not_hold_the_lane(self):
        pr = self._pr("doc/jay/retro-2026-10-25")
        assert kai_status.lane_state("jay", "team/jay", [pr]) == "free"

    def test_retro_pr_beside_a_parked_ticket(self):
        prs = [self._pr("fix/jay/issue-1116", "parked"), self._pr("doc/jay/retro-2026-10-25")]
        assert kai_status.lane_state("jay", "team/jay", prs) == "free"

    def test_ticket_branch_shape(self):
        assert kai_status.is_ticket_branch("fix/jay/issue-1116", "jay")
        assert kai_status.is_ticket_branch("docs/jay/issue-590", "jay")
        assert not kai_status.is_ticket_branch("doc/jay/retro-2026-10-25", "jay")
        assert not kai_status.is_ticket_branch("fix/ash/issue-1116", "jay")
        assert not kai_status.is_ticket_branch("fix/jay/issue-1116-followup", "jay")


class TestParseWorktrees:
    MAIN = Path("/repo")

    def test_keys_slots_by_name_and_others_by_path(self):
        porcelain = (
            "worktree /repo\nHEAD a\nbranch refs/heads/develop\n\n"
            "worktree /repo/.claude/worktrees/ash\nHEAD b\nbranch refs/heads/team/ash\n\n"
            "worktree /elsewhere/jay\nHEAD c\nbranch refs/heads/scratch\n"
        )
        assert kai_status.parse_worktrees(porcelain, self.MAIN) == {
            "ash": "team/ash",
            # A non-slot key is str(Path), so it's spelled with the OS separator.
            str(Path("/elsewhere/jay")): "scratch",
        }

    def test_detached_follows_the_same_keying(self):
        """PR #1196 QA round 1: a detached worktree was keyed by directory name
        unconditionally, so a detached main checkout listed as a slot and a
        detached `.../ash` elsewhere overwrote lane A's entry."""
        porcelain = (
            "worktree /repo\nHEAD a\ndetached\n\n"
            "worktree /repo/.claude/worktrees/ash\nHEAD b\nbranch refs/heads/team/ash\n\n"
            "worktree /tmp/ash\nHEAD c\ndetached\n"
        )
        assert kai_status.parse_worktrees(porcelain, self.MAIN) == {
            "ash": "team/ash",
            str(Path("/tmp/ash")): "(detached)",
        }


class TestRunAndMain:
    def test_missing_executable_is_a_command_error(self):
        """PR #1196 QA round 1: with `gh` off PATH, FileNotFoundError escaped
        and the script died after the Worktrees section."""
        with pytest.raises(kai_status.CommandError, match="could not run"):
            kai_status.run(["definitely-not-a-real-command-1195"])

    def test_empty_gh_output_is_an_empty_list(self, monkeypatch):
        monkeypatch.setattr(kai_status, "run", lambda cmd, cwd=None: "")
        assert kai_status.gh_json(["pr", "list"]) == []

    def test_every_section_runs_when_one_raises_unexpectedly(self, monkeypatch, capsys):
        def boom(*a, **k):
            raise ValueError("unexpected")

        monkeypatch.setattr(kai_status, "section_checkout", boom)
        monkeypatch.setattr(kai_status, "section_worktrees", lambda: (["wt"], {}))
        monkeypatch.setattr(kai_status, "gh_json", lambda args: [])
        monkeypatch.setattr(kai_status, "section_dependabot", lambda prs: ["dep"])
        monkeypatch.setattr(kai_status, "section_sessions", lambda prs, now: ["sessions"])
        assert kai_status.main(["--no-fetch"]) == 1
        out = capsys.readouterr().out
        assert "ERROR: ValueError: unexpected" in out
        assert "== Dependabot alerts ==\n  dep" in out

    def test_a_dependabot_section_failure_fails_the_report(self, monkeypatch, capsys):
        """#1863: the section reports its own error after the MALWARE: lines,
        and that self-reported ERROR still means exit code 1."""

        def fake_gh_json(args):
            query = " ".join(args)
            if "classification=general" in query:
                raise kai_status.CommandError("gh: API timeout")
            return (
                [[TestSectionDependabot._alert(7, name="evil-pkg")]]
                if ("classification=malware" in query)
                else []
            )

        monkeypatch.setattr(kai_status, "section_checkout", lambda: ["checkout"])
        monkeypatch.setattr(kai_status, "section_worktrees", lambda: (["worktrees"], {}))
        monkeypatch.setattr(kai_status, "gh_json", fake_gh_json)
        monkeypatch.setattr(kai_status, "section_sessions", lambda prs, now: ["sessions"])
        assert kai_status.main(["--no-fetch"]) == 1
        out = capsys.readouterr().out
        assert "MALWARE: pip evil-pkg <= 1.2.3 GHSA-x1-07-y2 alert #7, fix 1.2.3" in out
        assert "ERROR: CommandError: gh: API timeout" in out


LABELED_AT = "2026-10-24T00:00:00Z"
NOW = datetime(2026, 11, 12, tzinfo=UTC)


def _labeled(at=LABELED_AT, name="awaiting-contributor"):
    return {"event": "labeled", "created_at": at, "label": {"name": name}}


def _activity(
    timeline=(), reviews=(), review_comments=(), head_pushed_at: str | None = "2026-10-21T00:00:00Z"
):
    return {
        "timeline": [_labeled(), *timeline],
        "reviews": list(reviews),
        "review_comments": list(review_comments),
        "head_pushed_at": head_pushed_at,
    }


class TestWaitingDays:
    """kai.md "Stalled community PRs" (#1454): the wait starts at the latest
    `awaiting-contributor` label and ends at a push or an author reply."""

    def test_no_activity_since_the_label(self):
        activity = _activity(
            timeline=[
                {
                    "event": "commented",
                    "created_at": "2026-10-21T00:00:00Z",
                    "actor": {"login": "c"},
                },
                {"event": "cross-referenced", "created_at": "2026-11-06T00:00:00Z"},
            ]
        )
        assert kai_status.waiting_days(activity, "c", NOW) == 19

    @pytest.mark.parametrize(
        "where, reply",
        [
            (
                "timeline",
                {
                    "event": "commented",
                    "created_at": "2026-10-30T00:00:00Z",
                    "actor": {"login": "c"},
                },
            ),
            (
                "timeline",
                {
                    "event": "reviewed",
                    "submitted_at": "2026-10-30T00:00:00Z",
                    "user": {"login": "c"},
                },
            ),
            ("reviews", {"submitted_at": "2026-10-30T00:00:00Z", "user": {"login": "c"}}),
            # PR #1455 QA round 1: a review-thread reply is in neither the
            # timeline nor the reviews list (checked live on #631).
            ("review_comments", {"created_at": "2026-10-30T00:00:00Z", "user": {"login": "c"}}),
        ],
    )
    def test_an_author_reply_anywhere_ends_the_wait(self, where, reply):
        activity = _activity(**{where: [reply]})
        assert kai_status.waiting_days(activity, "c", NOW) is None

    def test_a_maintainer_reply_does_not_end_it(self):
        reply = {"created_at": "2026-11-01T00:00:00Z", "user": {"login": "m"}}
        activity = _activity(review_comments=[reply])
        assert kai_status.waiting_days(activity, "c", NOW) == 19

    def test_a_commit_made_before_the_label_but_pushed_after_ends_it(self):
        """PR #1455 QA round 1: the committer date is when it was committed,
        not pushed, so the head's first check suite times the push."""
        commit = {"event": "committed", "committer": {"date": "2026-10-20T00:00:00Z"}}
        activity = _activity(timeline=[commit], head_pushed_at="2026-10-30T00:00:00Z")
        assert kai_status.waiting_days(activity, "c", NOW) is None

    def test_head_pushed_before_the_label_keeps_it_waiting(self):
        commit = {"event": "committed", "committer": {"date": "2026-10-30T00:00:00Z"}}
        activity = _activity(timeline=[commit], head_pushed_at="2026-10-21T00:00:00Z")
        assert kai_status.waiting_days(activity, "c", NOW) == 19

    def test_without_a_check_suite_the_committer_date_is_used(self):
        commit = {"event": "committed", "committer": {"date": "2026-10-30T00:00:00Z"}}
        activity = _activity(timeline=[commit], head_pushed_at=None)
        assert kai_status.waiting_days(activity, "c", NOW) is None

    def test_a_force_push_ends_it(self):
        force = {"event": "head_ref_force_pushed", "created_at": "2026-10-30T00:00:00Z"}
        assert kai_status.waiting_days(_activity(timeline=[force]), "c", NOW) is None

    def test_the_latest_label_starts_the_wait(self):
        activity = _activity(timeline=[_labeled("2026-10-01T00:00:00Z")])
        assert kai_status.waiting_days(activity, "c", NOW) == 19

    def test_never_labeled(self):
        activity = _activity()
        activity["timeline"] = [_labeled(name="review-ready")]
        assert kai_status.waiting_days(activity, "c", NOW) is None


class TestSectionCommunityStalled:
    @staticmethod
    def pr(number, labels=("community", "awaiting-contributor"), can_modify=True):
        return {
            "number": number,
            "title": f"t{number}",
            "headRefOid": f"sha{number}",
            "author": {"login": "c", "is_bot": False},
            "labels": [{"name": n} for n in labels],
            "maintainerCanModify": can_modify,
        }

    def test_reports_only_prs_past_the_threshold(self):
        started = {
            "sha1": LABELED_AT,
            "sha2": "2026-10-30T00:00:00Z",
            "sha3": "2026-10-29T00:00:00Z",
        }

        def fetch(number, head_sha):
            activity = _activity()
            activity["timeline"] = [_labeled(started[head_sha])]
            return activity

        prs = [self.pr(1), self.pr(2), self.pr(3, can_modify=False)]
        assert kai_status.section_community(prs, [], NOW, fetch) == [
            "stalled: PR #1 [c] 19d awaiting-contributor, maintainer edits allowed  t1",
            "stalled: PR #3 [c] 14d awaiting-contributor, no maintainer edits  t3",
        ]

    def test_activity_fetched_only_for_awaiting_prs(self):
        def fetch(number, head_sha):
            raise AssertionError("fetched")

        pr = self.pr(1, labels=("community", "review-ready"))
        assert kai_status.section_community([pr], [], NOW, fetch) == ["nothing to do"]

    def test_a_failed_fetch_costs_only_that_pr(self):
        """PR #1455 QA round 1: one error used to take the whole section."""

        def fetch(number, head_sha):
            if number == 1:
                raise kai_status.CommandError("rate limited")
            return _activity()

        needs_intake = self.pr(3, labels=())
        lines = kai_status.section_community([self.pr(1), self.pr(2), needs_intake], [], NOW, fetch)
        assert lines == [
            "stall check failed: PR #1: CommandError: rate limited",
            "stalled: PR #2 [c] 19d awaiting-contributor, maintainer edits allowed  t2",
            "needs intake: PR #3 [c] t3",
        ]


SESSION_NOW = datetime(2026, 11, 20, 6, 0, tzinfo=UTC)


def _status(**overrides):
    status = {
        "name": "Rio",
        "updated": "2026-11-20T05:40Z",
        "state": "working",
        "pr": None,
        "issue": None,
        "round": None,
        "doing": "resolving the develop conflict",
        "waiting_on": None,
    }
    status.update(overrides)
    return status


def _team_pr(number, login="khuisman", labels=(), is_bot=False, branch=None, draft=False):
    return {
        "number": number,
        "headRefName": branch or f"fix/ash/issue-{number}",
        "author": {"login": login, "is_bot": is_bot},
        "labels": [{"name": n} for n in labels],
        "isDraft": draft,
    }


def _verdict(at, verdict="approved", name="Rio", rnd=2):
    body = f"## QA round {rnd} ({name}) @ abc1234: {verdict}\n\nResults.\n\n— {name}"
    return {"createdAt": at, "body": body}


def _view(state="OPEN", comments=(), reviews=()):
    return {"state": state, "comments": list(comments), "reviews": list(reviews)}


class TestSectionSessions:
    """kai_status.py's Sessions section (#1557)."""

    @staticmethod
    def write(root, slot, content):
        base = root if slot is None else root / ".claude" / "worktrees" / slot
        path = base / ".workspace" / "status.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content if isinstance(content, str) else json.dumps(content))

    @staticmethod
    def no_fetch(number):
        raise AssertionError(f"fetched PR #{number}")

    def section(self, root, prs=(), fetch=None):
        return kai_status.section_sessions(
            list(prs), SESSION_NOW, root=root, fetch=fetch or self.no_fetch
        )

    @staticmethod
    def flags(lines):
        # A FLAG opens the line, or follows the slot column (a malformed file),
        # never inside a status's own printed text.
        return [
            ln for ln in lines if ln.lstrip().startswith("FLAG:") or ln[15:].startswith("FLAG:")
        ]

    @staticmethod
    def published(lines):
        return [ln for ln in lines if not ln.endswith("no status published")]

    def test_fresh_working_entry_does_not_flag(self, tmp_path):
        self.write(tmp_path, "rio", _status())
        lines = self.section(tmp_path)
        assert lines[0] == "main checkout  no status published"
        assert self.published(lines) == [
            "rio            Rio: working; holds nothing; updated 20m ago; "
            "doing: resolving the develop conflict",
        ]

    def test_held_items_and_waiting_on_are_shown(self, tmp_path):
        self.write(
            tmp_path,
            None,
            _status(name="Kai", state="waiting-user", issue=1557, waiting_on="the user's yes"),
        )
        assert self.published(self.section(tmp_path)) == [
            "main checkout  Kai: waiting-user; issue #1557; updated 20m ago; "
            "doing: resolving the develop conflict; waiting on: the user's yes"
        ]

    def test_missing_file_is_no_status_never_idle(self, tmp_path):
        (tmp_path / ".claude" / "worktrees" / "ash").mkdir(parents=True)
        lines = self.section(tmp_path)
        assert "ash            no status published" in lines
        assert not any("idle" in ln for ln in lines)
        assert self.flags(lines) == []

    def test_reads_only_the_main_checkout_and_team_slots(self, tmp_path):
        """A throwaway worktree (an `agent-*` one) holds no team session."""
        self.write(tmp_path, "agent-a7a8053d", _status(name="worker"))
        self.write(tmp_path, "bob", _status(name="Bob"))
        lines = self.section(tmp_path)
        assert [ln.split()[0] for ln in lines[1:]] == list(kai_status.TEAM_SLOTS)
        assert lines[0].startswith("main checkout ")
        assert not any("worker" in ln for ln in lines)

    def test_team_slots_match_setup_team_sh(self):
        """TEAM_SLOTS copies WORKTREE_ROLES in scripts/setup_team.sh, the
        script that creates the slots; the two lists must stay the same."""
        script = (_SCRIPT_PATH.parent / "setup_team.sh").read_text()
        (m,) = re.finditer(r"^WORKTREE_ROLES=\(([^)]*)\)", script, re.MULTILINE)
        assert tuple(m[1].split()) == kai_status.TEAM_SLOTS

    def test_idle_naming_a_pr_or_issue_flags_and_claims_nothing(self, tmp_path):
        self.write(tmp_path, "rio", _status(state="idle", pr=1, issue=9))
        lines = self.section(tmp_path, [_team_pr(1)])
        assert self.flags(lines) == [
            "      FLAG: idle but still names PR #1 and issue #9; letting go sets pr and "
            "issue to null, so this claims nothing",
            "FLAG: open PR #1 (fix/ash/issue-1) is claimed by no status file",
        ]

    def test_idle_holding_nothing_does_not_flag(self, tmp_path):
        self.write(tmp_path, "rio", _status(state="idle"))
        assert self.flags(self.section(tmp_path)) == []

    def test_stale_working_entry_flags(self, tmp_path):
        self.write(tmp_path, "rio", _status(updated="2026-11-20T03:30Z"))
        assert self.flags(self.section(tmp_path)) == [
            "      FLAG: still working after 2h30m with no update (threshold 2h00m); "
            "the session may have stopped"
        ]

    def test_stale_threshold_applies_only_to_working(self, tmp_path):
        self.write(tmp_path, "rio", _status(updated="2026-11-19T03:30Z", state="idle"))
        self.write(tmp_path, "ash", _status(updated="2026-11-19T03:30Z", state="waiting-user"))
        assert self.flags(self.section(tmp_path)) == []

    @pytest.mark.parametrize(
        "content, problem",
        [
            ("{not json", "not valid JSON"),
            ("[1, 2]", "not a JSON object"),
            (json.dumps({"name": "Rio"}), "missing field(s): updated, state, pr"),
            (json.dumps(_status(state="busy")), "state is not one of"),
            (json.dumps(_status(updated="20 minutes ago")), "updated is not YYYY-MM-DDTHH:MMZ"),
            (json.dumps(_status(updated="2026-13-40T05:40Z")), "updated is not a real UTC time"),
            (json.dumps(_status(pr="1556")), "pr is not a positive integer or null"),
            (json.dumps(_status(pr=True)), "pr is not a positive integer or null"),
            (json.dumps(_status(doing=None)), "doing is not a non-empty string"),
            # PR #1561 QA round 1: an unhashable state raised TypeError and
            # nested JSON raised RecursionError, each ending the section.
            (json.dumps(_status(state={"a": 1})), "state is not one of"),
            (json.dumps(_status(state=["working"])), "state is not one of"),
            ("[" * 16000, "not valid JSON (RecursionError)"),
        ],
    )
    def test_malformed_file_flags_without_crashing(self, tmp_path, content, problem):
        self.write(tmp_path, "rio", content)
        self.write(tmp_path, "ash", _status(name="Ash"))
        lines = self.section(tmp_path)
        (bad,) = [ln for ln in lines if ln.startswith("rio")]
        assert bad.startswith("rio            FLAG: malformed status file: ")
        assert problem in bad
        assert any(ln.startswith("ash            Ash: working") for ln in lines)

    def test_oversized_file_is_not_parsed(self, tmp_path):
        self.write(tmp_path, "rio", " " * (kai_status.STATUS_MAX_BYTES + 1))
        (line,) = [ln for ln in self.section(tmp_path) if ln.startswith("rio")]
        assert "larger than" in line

    @staticmethod
    def status_path(root, slot):
        path = root / ".claude" / "worktrees" / slot / ".workspace" / "status.json"
        path.parent.mkdir(parents=True)
        return path

    @pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="no FIFOs on this platform")
    def test_fifo_is_malformed_and_never_opened(self, tmp_path):
        """PR #1561 QA round 1: opening a FIFO blocks until a writer comes,
        hanging the whole report."""
        os.mkfifo(self.status_path(tmp_path, "rio"))
        (line,) = [ln for ln in self.section(tmp_path) if ln.startswith("rio")]
        assert line == "rio            FLAG: malformed status file: not a regular file"

    @pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="no FIFOs on this platform")
    def test_symlink_to_a_fifo_is_not_followed(self, tmp_path):
        fifo = tmp_path / "fifo"
        os.mkfifo(fifo)
        self.status_path(tmp_path, "rio").symlink_to(fifo)
        (line,) = [ln for ln in self.section(tmp_path) if ln.startswith("rio")]
        assert line == "rio            FLAG: malformed status file: not a regular file"

    def test_directory_is_malformed(self, tmp_path):
        self.status_path(tmp_path, "rio").mkdir()
        (line,) = [ln for ln in self.section(tmp_path) if ln.startswith("rio")]
        assert line.endswith("not a regular file")

    def test_round_is_printed_without_a_hash(self, tmp_path):
        """PR #1561 QA round 1: `round #2` read as a reference to #2."""
        self.write(tmp_path, "rio", _status(state="waiting-agent", pr=1556, round=2))
        view = _view()
        (line,) = self.published(self.section(tmp_path, [_team_pr(1556)], fetch=lambda n: view))
        assert line.startswith("rio            Rio: waiting-agent; PR #1556, round 2; updated")

    def test_untrusted_text_is_printed_on_one_clean_line(self, tmp_path):
        doing = "line one\nFLAG: forged\x1b[31m red" + "x" * 500
        self.write(tmp_path, None, _status(name="Kai", doing=doing))
        lines = self.published(self.section(tmp_path))
        assert len(lines) == 1
        assert "\n" not in lines[0] and "\x1b" not in lines[0]
        assert "doing: line one FLAG: forged?[31m red" in lines[0]
        assert lines[0].endswith("...")
        assert self.flags(lines) == []

    def test_waiting_agent_after_a_newer_verdict_flags(self, tmp_path):
        self.write(tmp_path, "ash", _status(name="Ash", state="waiting-agent", pr=1556))
        view = _view(
            comments=[
                _verdict("2026-11-20T04:00:00Z", "sent back", rnd=1),
                {"createdAt": "2026-11-20T05:58:00Z", "body": "unrelated comment"},
                _verdict("2026-11-20T05:50:12Z"),
            ]
        )
        lines = self.section(tmp_path, [_team_pr(1556)], fetch=lambda n: view)
        assert self.flags(lines) == [
            "      FLAG: waiting-agent on PR #1556, but a QA verdict was posted after this "
            "status (2026-11-20T05:50Z): ## QA round 2 (Rio) @ abc1234: approved"
        ]

    def test_older_verdict_does_not_flag(self, tmp_path):
        self.write(tmp_path, "ash", _status(name="Ash", state="waiting-agent", pr=1556))
        view = _view(comments=[_verdict("2026-11-20T05:00:00Z", "sent back")])
        assert self.flags(self.section(tmp_path, [_team_pr(1556)], fetch=lambda n: view)) == []

    def test_verdict_in_the_status_minute_does_not_flag(self, tmp_path):
        """A QA session writes `updated` in the same minute it posts its
        verdict; the minute-precision timestamp can't order them."""
        self.write(tmp_path, "rio", _status(state="waiting-agent", pr=1556, round=2))
        view = _view(comments=[_verdict("2026-11-20T05:40:45Z")])
        assert self.flags(self.section(tmp_path, [_team_pr(1556)], fetch=lambda n: view)) == []

    def test_verdict_as_a_review_counts(self, tmp_path):
        self.write(tmp_path, "ash", _status(name="Ash", state="waiting-agent", pr=7))
        review = {"submittedAt": "2026-11-20T05:45:00Z", "body": _verdict("x")["body"]}
        view = _view(reviews=[review])
        flags = self.flags(self.section(tmp_path, [_team_pr(7)], fetch=lambda n: view))
        assert len(flags) == 1 and "waiting-agent on PR #7" in flags[0]

    @pytest.mark.parametrize("state", ["MERGED", "CLOSED"])
    def test_claimed_pr_that_is_no_longer_open_flags(self, tmp_path, state):
        self.write(tmp_path, "rio", _status(pr=1500))
        assert self.flags(self.section(tmp_path, fetch=lambda n: _view(state))) == [
            f"      FLAG: claims PR #1500, which is {state.lower()}"
        ]

    def test_unclaimed_team_pr_flags_but_community_and_bot_prs_do_not(self, tmp_path):
        self.write(tmp_path, "rio", _status(pr=1))
        prs = [
            _team_pr(1),
            _team_pr(2),
            _team_pr(3, login="kh-kev", labels=("community",)),
            _team_pr(4, login="someone"),
            _team_pr(5, login="app/dependabot", is_bot=True),
        ]
        assert self.flags(self.section(tmp_path, prs, fetch=lambda n: _view())) == [
            "FLAG: open PR #2 (fix/ash/issue-2) is claimed by no status file"
        ]

    @pytest.mark.parametrize(
        "pr",
        [
            pytest.param(_team_pr(10, labels=("parked",)), id="parked"),
            pytest.param(_team_pr(11, draft=True), id="draft"),
            pytest.param(_team_pr(12, branch="doc/jay/retro-2026-11-19"), id="retro"),
            pytest.param(_team_pr(13, branch="docs/kai/roadmap-2026-11-19"), id="roadmap"),
            pytest.param(_team_pr(14, branch="doc/kai/roadmap-2026-11-14"), id="old-roadmap"),
        ],
    )
    def test_prs_nobody_holds_by_design_need_no_claim(self, tmp_path, pr):
        """PR #1561 QA round 1: these flagged on every run and never cleared."""
        assert self.flags(self.section(tmp_path, [pr])) == []

    @pytest.mark.parametrize(
        "branch",
        ["docs/ash/roadmap-2026-11-19", "fix/jay/issue-1500-retro-fix", "doc/jay/retro"],
    )
    def test_lookalike_branches_still_need_a_claim(self, tmp_path, branch):
        flags = self.flags(self.section(tmp_path, [_team_pr(20, branch=branch)]))
        assert flags == [f"FLAG: open PR #20 ({branch}) is claimed by no status file"]

    def test_a_malformed_file_claims_nothing(self, tmp_path):
        self.write(tmp_path, "rio", json.dumps({"pr": 1}))
        flags = self.flags(self.section(tmp_path, [_team_pr(1)]))
        assert flags[-1] == "FLAG: open PR #1 (fix/ash/issue-1) is claimed by no status file"

    def test_a_failed_pr_fetch_costs_only_that_entry(self, tmp_path):
        self.write(tmp_path, "ash", _status(name="Ash", pr=1))
        self.write(tmp_path, "rio", _status(pr=2, updated="2026-11-20T01:00Z"))

        def fetch(number):
            if number == 1:
                raise kai_status.CommandError("rate limited")
            return _view()

        lines = self.section(tmp_path, [_team_pr(1), _team_pr(2)], fetch=fetch)
        assert "      PR check failed: #1: CommandError: rate limited" in lines
        assert any("still working after 5h00m" in ln for ln in lines)

    def test_each_claimed_pr_is_fetched_once(self, tmp_path):
        self.write(tmp_path, "ash", _status(name="Ash", pr=1))
        self.write(tmp_path, "rio", _status(pr=1))
        calls = []

        def fetch(number):
            calls.append(number)
            return _view()

        self.section(tmp_path, [_team_pr(1)], fetch=fetch)
        assert calls == [1]


class TestSectionDependabot:
    """#1835: the section asks for each alert classification by name, prints a
    malware alert on its own MALWARE: line ahead of the vulnerability rows, and
    never counts one toward "no open alerts"."""

    @staticmethod
    def _alert(number, ecosystem="pip", name="pkg", first_patched="1.2.3"):
        return {
            "number": number,
            "dependency": {"package": {"ecosystem": ecosystem, "name": name}},
            "security_advisory": {"severity": "critical", "ghsa_id": f"GHSA-x1-{number:02d}-y2"},
            "security_vulnerability": {
                "first_patched_version": {"identifier": first_patched},
                "vulnerable_version_range": "<= 1.2.3",
            },
        }

    def test_a_malware_alert_prints_on_its_own_line(self, monkeypatch):
        def fake_gh_json(args):
            query = " ".join(args)
            if "classification=malware" in query:
                return [[self._alert(7, name="evil-pkg")]]
            assert "classification=general" in query
            return [[]]

        monkeypatch.setattr(kai_status, "gh_json", fake_gh_json)
        assert kai_status.section_dependabot(lambda: []) == [
            "MALWARE: pip evil-pkg <= 1.2.3 GHSA-x1-07-y2 alert #7, fix 1.2.3"
        ]

    def test_no_alerts_of_either_kind_still_prints_no_open_alerts(self, monkeypatch):
        monkeypatch.setattr(kai_status, "gh_json", lambda args: [[]])
        assert kai_status.section_dependabot(lambda: []) == ["no open alerts"]

    def test_a_request_is_made_for_each_classification(self, monkeypatch):
        queries = []

        def fake_gh_json(args):
            queries.append(" ".join(args))
            return [[]]

        monkeypatch.setattr(kai_status, "gh_json", fake_gh_json)
        kai_status.section_dependabot(lambda: [])
        assert any("classification=malware&state=open" in q for q in queries)
        assert any("classification=general&state=open" in q for q in queries)
        assert not [q for q in queries if "classification=" not in q]

    def test_malware_lines_print_ahead_of_vulnerability_rows(self, monkeypatch):
        def fake_gh_json(args):
            query = " ".join(args)
            if "classification=malware" in query:
                return [[self._alert(7, name="evil-pkg")]]
            return [[self._alert(8, ecosystem="github-actions", name="action")]]

        monkeypatch.setattr(kai_status, "gh_json", fake_gh_json)
        lines = kai_status.section_dependabot(lambda: [])
        assert lines[0] == "MALWARE: pip evil-pkg <= 1.2.3 GHSA-x1-07-y2 alert #7, fix 1.2.3"
        assert lines[1] == "github-actions action: alert #8 (critical), fix 1.2.3"

    def test_a_malware_alert_without_a_patched_version_leaves_the_line_plain(self, monkeypatch):
        def fake_gh_json(args):
            if "classification=malware" in " ".join(args):
                return [[self._alert(7, name="evil-pkg", first_patched=None)]]
            return [[]]

        monkeypatch.setattr(kai_status, "gh_json", fake_gh_json)
        assert kai_status.section_dependabot(lambda: []) == [
            "MALWARE: pip evil-pkg <= 1.2.3 GHSA-x1-07-y2 alert #7"
        ]

    def test_a_general_query_failure_keeps_the_malware_lines(self, monkeypatch):
        """#1843: main()'s per-section ERROR contract used to drop the MALWARE:
        lines when the general query failed after them. #1863: the failure
        still fails the report, as a SectionFailed carrying the lines."""

        def fake_gh_json(args):
            if "classification=malware" in " ".join(args):
                return [[self._alert(7, name="evil-pkg")]]
            raise kai_status.CommandError("gh: API timeout")

        monkeypatch.setattr(kai_status, "gh_json", fake_gh_json)
        with pytest.raises(kai_status.SectionFailed) as caught:
            kai_status.section_dependabot(lambda: [])
        lines = caught.value.lines
        assert lines[0] == "MALWARE: pip evil-pkg <= 1.2.3 GHSA-x1-07-y2 alert #7, fix 1.2.3"
        assert len(lines) == 2
        assert lines[1].startswith("ERROR: CommandError: gh: API timeout")

    def test_a_git_show_failure_keeps_the_malware_lines(self, monkeypatch):
        def fake_gh_json(args):
            if "classification=malware" in " ".join(args):
                return [[self._alert(7, name="evil-pkg")]]
            return [[self._alert(8)]]

        def fake_run(cmd):
            raise kai_status.CommandError("fatal: bad object")

        monkeypatch.setattr(kai_status, "gh_json", fake_gh_json)
        monkeypatch.setattr(kai_status, "run", fake_run)
        with pytest.raises(kai_status.SectionFailed) as caught:
            kai_status.section_dependabot(lambda: [])
        lines = caught.value.lines
        assert lines[0] == "MALWARE: pip evil-pkg <= 1.2.3 GHSA-x1-07-y2 alert #7, fix 1.2.3"
        assert len(lines) == 2
        assert lines[1].startswith("ERROR: CommandError: fatal: bad object")

    def test_a_pr_list_failure_keeps_the_malware_lines(self, monkeypatch):
        """#1863: main() used to fetch the PR list before the malware query,
        so a failed fetch dropped the MALWARE: lines too."""

        def fake_gh_json(args):
            query = " ".join(args)
            if "classification=malware" in query:
                return [[self._alert(7, name="evil-pkg")]]
            return [[]]

        def fetch_prs():
            raise kai_status.CommandError("gh: no such host")

        monkeypatch.setattr(kai_status, "gh_json", fake_gh_json)
        with pytest.raises(kai_status.SectionFailed) as caught:
            kai_status.section_dependabot(fetch_prs)
        lines = caught.value.lines
        assert lines[0] == "MALWARE: pip evil-pkg <= 1.2.3 GHSA-x1-07-y2 alert #7, fix 1.2.3"
        assert len(lines) == 2
        assert lines[1].startswith("ERROR: CommandError: gh: no such host")

    def test_a_package_with_both_alert_types_marks_its_version_bump_row(self, monkeypatch):
        def fake_gh_json(args):
            if "classification=malware" in " ".join(args):
                return [[self._alert(7, name="pkg")]]
            return [[self._alert(8, name="pkg")]]

        monkeypatch.setattr(kai_status, "gh_json", fake_gh_json)
        monkeypatch.setattr(kai_status, "run", lambda cmd: "")
        monkeypatch.setattr(kai_status, "package_status", lambda *a: "fixed on develop")
        monkeypatch.setattr(kai_status, "user_reach", lambda tree: "ships")
        lines = kai_status.section_dependabot(lambda: [])
        assert lines[0] == "MALWARE: pip pkg <= 1.2.3 GHSA-x1-07-y2 alert #7, fix 1.2.3"
        assert lines[1] == "pkg: 1 alert(s) (1 critical)"
        assert lines[2] == "      status: fixed on develop"
        assert lines[3] == (
            "      malware: this package also has an open malware alert — "
            "a version bump alone is not the fix"
        )
        assert lines[4] == "      reach: ships"

    def test_a_same_named_package_in_another_ecosystem_is_not_marked(self, monkeypatch):
        """#1863: the marker matched names only, so an npm malware alert
        marked a pip package that merely shares the name."""

        def fake_gh_json(args):
            if "classification=malware" in " ".join(args):
                return [[self._alert(7, ecosystem="npm", name="pkg")]]
            return [[self._alert(8, name="pkg")]]

        monkeypatch.setattr(kai_status, "gh_json", fake_gh_json)
        monkeypatch.setattr(kai_status, "run", lambda cmd: "")
        monkeypatch.setattr(kai_status, "package_status", lambda *a: "fixed on develop")
        monkeypatch.setattr(kai_status, "user_reach", lambda tree: "ships")
        lines = kai_status.section_dependabot(lambda: [])
        assert lines[1] == "pkg: 1 alert(s) (1 critical)"
        assert not [ln for ln in lines[1:] if "malware" in ln]

    def test_a_same_fold_non_pip_name_is_not_marked(self, monkeypatch):
        """#1917: the marker used pip's PEP 503 fold on every ecosystem, so
        an npm malware alert on `foo_bar` marked npm `foo-bar` too."""

        def fake_gh_json(args):
            if "classification=malware" in " ".join(args):
                return [[self._alert(7, ecosystem="npm", name="foo_bar")]]
            return [[self._alert(8, ecosystem="npm", name="foo-bar")]]

        monkeypatch.setattr(kai_status, "gh_json", fake_gh_json)
        lines = kai_status.section_dependabot(lambda: [])
        assert lines[0] == "MALWARE: npm foo_bar <= 1.2.3 GHSA-x1-07-y2 alert #7, fix 1.2.3"
        assert lines[1] == "npm foo-bar: alert #8 (critical), fix 1.2.3"
        assert not [ln for ln in lines[1:] if "malware" in ln]

    def test_a_non_pip_marker_still_matches_case_only(self, monkeypatch):
        """#1917: npm's own case-insensitive match survives — `Foo-Bar`
        still marks `foo-bar`."""

        def fake_gh_json(args):
            if "classification=malware" in " ".join(args):
                return [[self._alert(7, ecosystem="npm", name="Foo-Bar")]]
            return [[self._alert(8, ecosystem="npm", name="foo-bar")]]

        monkeypatch.setattr(kai_status, "gh_json", fake_gh_json)
        lines = kai_status.section_dependabot(lambda: [])
        assert lines[1] == "npm foo-bar: alert #8 (critical), fix 1.2.3"
        assert lines[2] == (
            "      malware: this package also has an open malware alert — "
            "a version bump alone is not the fix"
        )

    def test_a_same_fold_pip_name_still_gets_the_marker(self, monkeypatch):
        """#1917: pip keeps its PEP 503 fold — `foo_bar` still marks
        `foo.bar`."""

        def fake_gh_json(args):
            if "classification=malware" in " ".join(args):
                return [[self._alert(7, name="foo_bar")]]
            return [[self._alert(8, name="foo.bar")]]

        monkeypatch.setattr(kai_status, "gh_json", fake_gh_json)
        monkeypatch.setattr(kai_status, "run", lambda cmd: "")
        monkeypatch.setattr(kai_status, "package_status", lambda *a: "fixed on develop")
        monkeypatch.setattr(kai_status, "user_reach", lambda tree: "ships")
        lines = kai_status.section_dependabot(lambda: [])
        assert any("malware: this package" in ln for ln in lines)

    def test_a_non_pip_row_with_both_alert_types_gets_the_marker(self, monkeypatch):
        """#1863: a GitHub Action with both alert types used to print a plain
        fix version; it gets the same marker its pip row would."""

        def fake_gh_json(args):
            query = " ".join(args)
            if "classification=malware" in query:
                return [[self._alert(7, ecosystem="github-actions", name="action")]]
            return [[self._alert(8, ecosystem="github-actions", name="action")]]

        monkeypatch.setattr(kai_status, "gh_json", fake_gh_json)
        lines = kai_status.section_dependabot(lambda: [])
        assert (
            lines[0] == "MALWARE: github-actions action <= 1.2.3 GHSA-x1-07-y2 alert #7, fix 1.2.3"
        )
        assert lines[1] == "github-actions action: alert #8 (critical), fix 1.2.3"
        assert lines[2] == (
            "      malware: this package also has an open malware alert — "
            "a version bump alone is not the fix"
        )
