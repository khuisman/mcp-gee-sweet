"""Tests for scripts/qa_compile_results.py (#1067): shard reports and one-line specs
into docs/qa/tests/*.md. Loaded via importlib like the other script tests."""

import importlib.util
import sys
from pathlib import Path

import pytest

_SCRIPT_PATH = Path(__file__).resolve().parent.parent / "scripts" / "qa_compile_results.py"
_spec = importlib.util.spec_from_file_location("qa_compile_results", _SCRIPT_PATH)
assert _spec is not None and _spec.loader is not None
qc = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = qc  # @dataclass resolves annotations through sys.modules
_spec.loader.exec_module(qc)

TAG = "testosaurus release pass"
DATE = "2026-12-05"

ALPHA = """# Alpha

### TC-D07: Seven
**Checks**
- one

### TC-D08: Eight ⚠️ destructive
- two

---

## Group two

### TC-D09: Nine (#12)
- three
"""

BETA = """# Beta

### TC-D09: A different nine ⚠️ requires-oauth
- four
"""


@pytest.fixture
def tests_dir(tmp_path):
    d = tmp_path / "tests"
    d.mkdir()
    (d / "alpha.md").write_text(ALPHA, encoding="utf-8")
    (d / "beta.md").write_text(BETA, encoding="utf-8")
    return d


@pytest.fixture
def run(tests_dir, tmp_path):
    """Write the named inputs and run main() on them."""

    def _run(*flags, **inputs):
        paths = []
        for name, text in inputs.items():
            stem, _, ext = name.rpartition("_")
            path = tmp_path / f"{stem}.{ext}"
            path.write_text(text, encoding="utf-8")
            paths.append(str(path))
        args = [*paths, "--date", DATE, "--tag", TAG, "--tests-dir", str(tests_dir), *flags]
        return qc.main(args)

    return _run


def result(status="✅ PASS", note="Observed.", date=DATE, tag=TAG):
    return f"**Result ({date}) {status} — {tag}, shard A on `sa`** — {note}"


def section(text, heading):
    """A test file's text from one heading to the next heading or rule."""
    body = text[text.index(heading) :].split("\n")
    out = [body[0]]
    for line in body[1:]:
        if line.startswith(("## ", "### ")) or line == "---":
            break
        out.append(line)
    return "\n".join(out)


def assert_only_added(before, after):
    rest = iter(after.split("\n"))
    assert all(line in rest for line in before.split("\n"))


class TestExpandIds:
    def test_range_keeps_zero_padding(self):
        assert qc.expand_ids("TC-D07..D10") == ["TC-D07", "TC-D08", "TC-D09", "TC-D10"]

    def test_range_end_forms(self):
        want = ["TC-D217", "TC-D218"]
        assert qc.expand_ids("TC-D217..TC-D218") == want
        assert qc.expand_ids("TC-D217..218") == want

    def test_comma_list(self):
        assert qc.expand_ids("TC-R03e,TC-D01..D02") == ["TC-R03e", "TC-D01", "TC-D02"]

    @pytest.mark.parametrize("bad", ["TC-D01..DOC03", "TC-D05..D02", "D01..D03", "TC-D01..x"])
    def test_bad_range(self, bad):
        with pytest.raises(ValueError, match="range"):
            qc.expand_ids(bad)


class TestSpec:
    def test_default_explicit_and_exact_placement(self, run, tests_dir):
        spec = "# comment\n@alpha.md default PASS on `sa`\nTC-D08 FAIL wrong value, #99\n"
        assert run(spec_txt=spec) == 0
        text = (tests_dir / "alpha.md").read_text(encoding="utf-8")
        assert section(text, "### TC-D07").rstrip() == (
            f"### TC-D07: Seven\n**Checks**\n- one\n\n**Result ({DATE}) ✅ PASS — {TAG}**\non `sa`"
        )
        assert f"❌ FAIL — {TAG}**\nwrong value, #99\n\n---" in text
        assert_only_added(ALPHA, text)

    def test_unreported_case_gets_pending(self, run, tests_dir, capsys):
        assert run(spec_txt="@alpha.md\nTC-D07 PASS\n") == 0
        text = (tests_dir / "alpha.md").read_text(encoding="utf-8")
        assert text.count("⏳ pending") == 2
        assert "Not reported, alpha.md: TC-D08, TC-D09" in capsys.readouterr().out
        assert (tests_dir / "beta.md").read_text(encoding="utf-8") == BETA

    def test_rerun_adds_nothing(self, run, tests_dir):
        spec = "@alpha.md\nTC-D07..D08 PASS ok\n"
        assert run(spec_txt=spec) == 0
        once = (tests_dir / "alpha.md").read_bytes()
        assert run(spec_txt=spec) == 0
        assert (tests_dir / "alpha.md").read_bytes() == once

    def test_dry_run_writes_nothing(self, run, tests_dir):
        assert run("--dry-run", spec_txt="@alpha.md default PASS\n") == 0
        assert (tests_dir / "alpha.md").read_text(encoding="utf-8") == ALPHA

    @pytest.mark.parametrize(
        ("spec", "message"),
        [
            ("TC-D07 PASS\n", "before any @file"),
            ("@alpha.md\nTC-D07 PASSED\n", "unknown status 'PASSED'"),
            ("@alpha.md\nTC-D07\n", "unknown status ''"),
            ("@alpha.md default OK\n", "unknown status 'OK'"),
            ("@alpha.md\nTC-D77 PASS\n", "not in alpha.md: TC-D77"),
            ("@gamma.md default PASS\n", "no test file gamma.md"),
        ],
    )
    def test_problems_write_nothing(self, run, tests_dir, capsys, spec, message):
        assert run(spec_txt="@beta.md default PASS\n" + spec if spec[0] == "@" else spec) == 1
        assert message in capsys.readouterr().err
        assert (tests_dir / "alpha.md").read_text(encoding="utf-8") == ALPHA
        assert (tests_dir / "beta.md").read_text(encoding="utf-8") == BETA


class TestTestFiles:
    def test_unusual_line_separators_survive(self, run, tests_dir):
        odd = "### TC-X01: Odd\n- a\vb, c\x0cd, e\u2028f, g\rh\n"
        (tests_dir / "odd.md").write_bytes(odd.encode())
        assert run(spec_txt="@odd.md default PASS\n") == 0
        after = (tests_dir / "odd.md").read_bytes().decode()
        assert after.startswith(odd)

    def test_repeated_id_in_one_file_gets_an_entry_per_heading(self, run, tests_dir):
        (tests_dir / "twice.md").write_text(
            "### TC-W10: First\n- a\n\n### TC-W10: Second\n- b\n", encoding="utf-8"
        )
        assert run(spec_txt="@twice.md default PASS\n") == 0
        text = (tests_dir / "twice.md").read_text(encoding="utf-8")
        assert text.count(TAG) == 2
        assert TAG in section(text, "### TC-W10: First")
        assert TAG in section(text, "### TC-W10: Second")

    def test_headings_and_rules_in_a_fence_dont_end_a_case(self, run, tests_dir):
        body = "### TC-X02: Fence\n````markdown\n```\n## Not a heading\n---\n```\n````\n- check\n"
        (tests_dir / "fence.md").write_text(body, encoding="utf-8")
        assert run(spec_txt="@fence.md default PASS\n") == 0
        assert (tests_dir / "fence.md").read_text(encoding="utf-8").startswith(body)

    def test_entry_goes_after_text_that_follows_a_rule(self, run, tests_dir):
        body = "### TC-X03: Rule\n- a\n\n---\n\nolder result\n\n---\n\n### TC-X04: Next\n- b\n"
        (tests_dir / "rule.md").write_text(body, encoding="utf-8")
        assert run(spec_txt="@rule.md\nTC-X03..X04 PASS\n") == 0
        text = (tests_dir / "rule.md").read_text(encoding="utf-8")
        assert f"older result\n\n**Result ({DATE}) ✅ PASS — {TAG}**\n\n---\n\n### TC-X04" in text


class TestReports:
    def test_full_paragraphs_without_the_shards_own_notes(self, run, tests_dir, capsys):
        report = (
            "# Shard A\nRun folder: x\n\n## Stale case wording\n- TC-D08: old\n\n"
            f"## TC-D07: Seven\n{result(note='First line.')}\n\n- a detail\n\n"
            "```\n## output, not a heading\n```\n\n"
            "### Side defect\nnot for the test file\n\n"
            f"## TC-D08: Eight\n{result('⚠️ PARTIAL')}\n\n---\n\n## Cleanup\ntrashed the folder\n"
        )
        assert run(a_md=report) == 0
        text = (tests_dir / "alpha.md").read_text(encoding="utf-8")
        seven = section(text, "### TC-D07")
        assert "First line.\n\n- a detail\n\n```" in seven
        assert f"{result('⚠️ PARTIAL')}\n\n---\n\n## Group two" in text
        for leaked in ("Cleanup", "trashed", "Side defect", "not for the test file", "Stale"):
            assert leaked not in text
        out = capsys.readouterr().out
        for heading in ("# Shard A", "## Stale case wording", "### Side defect", "## Cleanup"):
            assert f"  {heading}\n" in out
        assert_only_added(ALPHA, text)

    def test_windows_line_endings_stay_out_of_the_test_files(self, tests_dir, tmp_path):
        report = tmp_path / "a.md"
        body = f"## TC-D07: Seven\n{result()}\n\n- more\n\n---\n\n## Cleanup\nx\n"
        report.write_bytes(body.replace("\n", "\r\n").encode())
        args = [str(report), "--date", DATE, "--tag", TAG, "--tests-dir", str(tests_dir)]
        before = (tests_dir / "beta.md").read_bytes()
        (tests_dir / "alpha.md").write_bytes(ALPHA.encode())
        assert qc.main(args) == 0
        added = (tests_dir / "alpha.md").read_bytes()
        assert b"\r" not in added
        assert f"{result()}\n\n- more\n\n### TC-D08".encode() in added
        assert (tests_dir / "beta.md").read_bytes() == before

    def test_unreported_case_is_printed_and_pending_only_with_full(self, run, tests_dir, capsys):
        report = f"## TC-D07: Seven\n{result()}\n"
        assert run(a_md=report) == 0
        assert "Not reported, alpha.md: TC-D08, TC-D09" in capsys.readouterr().out
        assert "pending" not in (tests_dir / "alpha.md").read_text(encoding="utf-8")
        assert run("--full", a_md=report) == 0
        text = (tests_dir / "alpha.md").read_text(encoding="utf-8")
        assert text.count("⏳ pending") == 2
        assert text.count("✅ PASS") == 1

    @pytest.mark.parametrize(
        "heading", ["TC-D09: Nine", "TC-D09: nine (#12)", "TC-D09 (alpha.md): whatever"]
    )
    def test_id_in_two_files_is_placed_by_title_or_file(self, run, tests_dir, heading):
        assert run(a_md=f"## {heading}\n{result()}\n") == 0
        text = (tests_dir / "alpha.md").read_text(encoding="utf-8")
        assert TAG in section(text, "### TC-D09")
        assert (tests_dir / "beta.md").read_text(encoding="utf-8") == BETA

    def test_start_of_a_long_title_is_enough(self, run, tests_dir):
        (tests_dir / "beta.md").write_text(
            "### TC-D09: One two three four five\n- x\n", encoding="utf-8"
        )
        assert run(a_md=f"## TC-D09: One two three four\n{result()}\n") == 0
        assert TAG in (tests_dir / "beta.md").read_text(encoding="utf-8")

    def test_one_entry_for_several_cases(self, run, tests_dir):
        assert run(a_md=f"## TC-D07 / TC-D08 (unit tests)\n{result()}\n") == 0
        assert (tests_dir / "alpha.md").read_text(encoding="utf-8").count(TAG) == 2

    def test_real_result_replaces_a_skip_from_another_shard(self, run, tests_dir):
        skip = f"## TC-D07: Seven\n{result('⏭️ SKIP', 'needs OAuth')}\n"
        real = f"## TC-D07: Seven\n{result('❌ FAIL', 'broken, #5', '2026-12-06')}\n"
        assert run(a_md=real, b_md=skip) == 0
        text = (tests_dir / "alpha.md").read_text(encoding="utf-8")
        assert "broken, #5" in text
        assert "needs OAuth" not in text

    def test_two_real_results_are_both_kept(self, run, tests_dir, capsys):
        one = f"## TC-D07: Seven\n{result(note='as SA')}\n"
        two = f"## TC-D07: Seven\n{result('❌ FAIL', 'as OAuth, #5')}\n"
        assert run(a_md=one, b_md=two) == 0
        text = (tests_dir / "alpha.md").read_text(encoding="utf-8")
        assert text.index("as SA") < text.index("as OAuth, #5")
        assert "alpha.md TC-D07: a.md PASS, b.md FAIL" in capsys.readouterr().out

    def test_rerun_adds_nothing(self, run, tests_dir):
        report = f"## TC-D07: Seven\n{result()}\n\n- more\n"
        assert run("--full", a_md=report) == 0
        once = (tests_dir / "alpha.md").read_bytes()
        assert run("--full", a_md=report) == 0
        assert (tests_dir / "alpha.md").read_bytes() == once

    def test_changed_entry_on_a_rerun_is_refused(self, run, tests_dir, capsys):
        assert run(a_md=f"## TC-D07: Seven\n{result()}\n") == 0
        once = (tests_dir / "alpha.md").read_bytes()
        assert run(a_md=f"## TC-D07: Seven\n{result('❌ FAIL', 'x, #5')}\n") == 1
        assert "already has a different" in capsys.readouterr().err
        assert (tests_dir / "alpha.md").read_bytes() == once

    @pytest.mark.parametrize("old", ["\n\n- wrong extra claim", "\n\n- one\n- two"])
    def test_shortened_entry_on_a_rerun_is_refused(self, run, tests_dir, capsys, old):
        assert run(a_md=f"## TC-D07: Seven\n{result()}{old}\n") == 0
        once = (tests_dir / "alpha.md").read_bytes()
        assert run(a_md=f"## TC-D07: Seven\n{result()}\n") == 1
        assert "already has a different" in capsys.readouterr().err
        assert (tests_dir / "alpha.md").read_bytes() == once

    def test_result_dropped_from_a_report_on_a_rerun_is_refused(self, run, capsys):
        one, two = result(note="as SA"), result("❌ FAIL", "wrong case", "2026-12-06")
        assert run(a_md=f"## TC-D07: Seven\n{one}\n\n{two}\n") == 0
        assert run(a_md=f"## TC-D07: Seven\n{one}\n") == 1
        assert "already has a different" in capsys.readouterr().err

    @pytest.mark.parametrize(
        ("wrong", "right"),
        [("TC-D07: Seven", "TC-D08: Eight"), ("TC-D09: Nine", "TC-D09: A different nine")],
    )
    def test_result_moved_to_another_case_on_a_rerun_is_refused(
        self, run, tests_dir, capsys, wrong, right
    ):
        # The second pair moves it to another file, so no input touches the first one.
        fail = result("❌ FAIL", "still pending a fix, #5")
        assert run(a_md=f"## {wrong}\n{fail}\n") == 0
        once = {p.name: p.read_bytes() for p in tests_dir.iterdir()}
        assert run(a_md=f"## {right}\n{fail}\n") == 1
        assert f"alpha.md: {wrong[:6]} has a {TAG!r} entry" in capsys.readouterr().err
        assert {p.name: p.read_bytes() for p in tests_dir.iterdir()} == once

    def test_pending_entry_of_a_still_unreported_case_may_stay(self, run, tests_dir):
        report = f"## TC-D07: Seven\n{result()}\n"
        assert run("--full", a_md=report) == 0
        once = (tests_dir / "alpha.md").read_bytes()
        assert run(a_md=report) == 0
        assert (tests_dir / "alpha.md").read_bytes() == once

    @pytest.mark.parametrize("marker", ["- ", "1. ", "* - "])
    def test_fence_on_a_list_item_hides_nothing(self, run, tests_dir, marker):
        fence = f"{marker}```json\n  # not a heading\n  ```"
        report = (
            f"## TC-D07: Seven\n{result()}\n\n{fence}\n\n"
            f"## TC-D08: Eight\n{result('❌ FAIL', 'broken, #5')}\n\n"
            f"## TC-D09: Nine\n{result()}\n\n{fence}\n"
        )
        assert run(a_md=report) == 0
        text = (tests_dir / "alpha.md").read_text(encoding="utf-8")
        assert "broken, #5" in section(text, "### TC-D08")
        assert "broken, #5" not in section(text, "### TC-D07")
        assert text.count("✅ PASS") == 2

    def test_inline_code_in_triple_backticks_opens_no_fence(self, run, tests_dir):
        report = f"## TC-D07: Seven\n{result()}\n\n```x``` it said\n\n## TC-D08: E\n{result()}\n"
        assert run(a_md=report) == 0
        assert (tests_dir / "alpha.md").read_text(encoding="utf-8").count(TAG) == 2

    @pytest.mark.parametrize(
        "heading",
        [
            "TC-D07 and TC-D08: x",
            "TC-D07 & TC-D08: x",
            "TC-D07 + TC-D08: x",
            "TC-D07 \u2013 TC-D09: x",
            "TC-D07-TC-D09: x",
            "TC-D07, TC-D08 and TC-D09: x",
            "TC-D07 and D08: x",
            "TC-D07 \u2013 D09",
            "TC-D07 and D08, D09: x",
            "TC-D07 and D08 / D09: x",
            "TC-D07 & D08 & D09: x",
            "TC-D07 and D08 both: x",
            "TC-D07 (alpha.md) and D08: x",
            "TC-D07 or D08: x",
            "TC-D07; D08: x",
            "TC-D07 and 08, 09: x",
            "TC-D07 \u2013 08, 09: x",
            "TC-D07 (alpha.md) / 08: x",
        ],
    )
    def test_joined_ids_are_refused(self, run, tests_dir, capsys, heading):
        assert run("--full", a_md=f"## {heading}\n{result()}\n") == 1
        assert "write every ID in full" in capsys.readouterr().err
        assert (tests_dir / "alpha.md").read_text(encoding="utf-8") == ALPHA

    @pytest.mark.parametrize(
        "heading",
        [
            "TC-D07: Seven, same as TC-D08",
            "TC-D07: Seven, like D08 and D09",
            "TC-D07 \u2014 3 rows",
            "TC-D07 (alpha.md): x",
            "TC-D07 (alpha.md), steps 2 and 3 only",
        ],
    )
    def test_other_ids_and_numbers_in_a_title_are_fine(self, run, tests_dir, heading):
        assert run(a_md=f"## {heading}\n{result()}\n") == 0
        text = (tests_dir / "alpha.md").read_text(encoding="utf-8")
        assert text.count(TAG) == 1
        assert TAG in section(text, "### TC-D07")

    def test_same_file_name_in_two_folders(self, tests_dir, tmp_path, capsys):
        paths = []
        for folder, tc, note in (("a", "TC-D07", "First"), ("b", "TC-D08", "Second")):
            (tmp_path / folder).mkdir()
            path = tmp_path / folder / "report.md"
            path.write_text(f"## {tc}: x\n{result()}\n\n## {note} defect\nx\n", encoding="utf-8")
            paths.append(str(path))
        args = ["--date", DATE, "--tag", TAG, "--tests-dir", str(tests_dir)]
        assert qc.main([*paths, *args]) == 0
        out = capsys.readouterr().out
        for path, note in zip(paths, ("First", "Second"), strict=True):
            assert f"Left out of {path} (not a case result):\n  ## {note} defect" in out

    @pytest.mark.parametrize(
        ("status", "kept"),
        [("⏭️ SKIP", "⏭️ SKIP"), ("❌ FAIL", "❌ FAIL"), ("⏳ pending", "⏳ pending")],
    )
    @pytest.mark.parametrize("spec_first", [True, False])
    def test_a_report_beats_a_specs_default(self, run, tests_dir, status, kept, spec_first):
        inputs = {
            "s_txt": "@alpha.md default PASS whole file\n",
            "a_md": f"## TC-D07: Seven\n{result(status, 'what the shard saw')}\n",
        }
        names = list(inputs) if spec_first else list(reversed(inputs))
        assert run(**{n: inputs[n] for n in names}) == 0
        text = (tests_dir / "alpha.md").read_text(encoding="utf-8")
        seven = section(text, "### TC-D07")
        assert kept in seven
        assert "whole file" not in seven
        assert text.count("whole file") == 2

    @pytest.mark.parametrize(
        ("report", "message"),
        [
            (f"## TC-D09\n{result()}\n", "could be any of"),
            (f"## TC-D77: Gone\n{result()}\n", "TC-D77 isn't in any test file"),
            (f"## TC-D07 (beta.md): Seven\n{result()}\n", "TC-D07 isn't in beta.md"),
            (f"## TC-D07 / D08: x\n{result()}\n", "write every ID in full"),
            (f"## TC-D07..D08: x\n{result()}\n", "write every ID in full"),
            (f"## Extra checks\n{result()}\n", "no TC-ID"),
            (f"## TC-D07: Seven\n{result(tag='other pass')}\n", f"no {TAG!r}"),
            ("## TC-D07: Seven\n**Result: PASS**\n", "can't read the date and status"),
            (f"## TC-D07: Seven\n{result(note='in /Users/someone/x')}\n", "/Users/someone"),
            (f"## TC-D07: Seven\n{result(note='id 1AbC' + 'dE5f' * 8)}\n", "placeholder"),
            (f"## TC-D07: Seven\n{result()}\n```\nopen\n", "code fence never closed"),
            ("# Shard A\nnothing ran\n", "no results found"),
            (f"## TC-D07: Seven\n{result()}\n```\n## TC-D08: x\n```\n", "inside a code fence"),
            (f"## TC-D07: Seven\n{result()}\n```\n{result()}\n```\n", "inside a code fence"),
            (f"## TC-D07: Seven\n{result(note='on 0A' + 'bC3dE' * 3 + 'VA')}\n", "placeholder"),
            (
                f"## TC-D07: Seven\n{result(note='c_0a1b2c@group.calendar.google.com')}\n",
                "placeholder",
            ),
        ],
    )
    def test_problems_write_nothing(self, run, tests_dir, capsys, report, message):
        good = f"## TC-D08: Eight\n{result()}\n"
        assert run(good_md=good, bad_md=report) == 1
        assert message in capsys.readouterr().err
        assert (tests_dir / "alpha.md").read_text(encoding="utf-8") == ALPHA
        assert (tests_dir / "beta.md").read_text(encoding="utf-8") == BETA

    def test_commit_shas_and_test_names_are_not_flagged(self, run):
        note = f"at {'0a1b2c3d' * 5}, `TestUploadLocalFileConvertMarkdown`"
        assert run(a_md=f"## TC-D07: Seven\n{result(note=note)}\n") == 0


def test_summary_counts_reports_and_specs_together(run, capsys):
    report = f"## TC-D07: Seven\n{result()}\n"
    assert run(a_md=report, s_txt="@beta.md\nTC-D09 SKIP later\n") == 0
    out = capsys.readouterr().out
    assert "| alpha | 1 | 0 | 0 | 0 | 0 |" in out
    assert "| beta | 0 | 0 | 0 | 1 | 0 |" in out
    assert "| **Total** | **1** | **0** | **0** | **1** | **0** |" in out


def test_tag_has_no_default(tmp_path, capsys):
    spec = tmp_path / "s.txt"
    spec.write_text("@alpha.md default PASS\n", encoding="utf-8")
    with pytest.raises(SystemExit):
        qc.main([str(spec), "--date", DATE])
    assert "--tag" in capsys.readouterr().err
