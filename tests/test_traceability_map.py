"""The traceability map: every requirement and every defect, with links that can be checked on disk.

``scripts/build_traceability_map.py`` reads the two registers. These tests build a small synthetic repository, give it
rows whose right answer is known, and require the builder to find that answer: a finished row with a named test, a
finished row with none, a row that names a test that does not exist, a Deno test, a CI workflow, a process rule.
The last tests run the builder on the real registers and require the stored map to agree with them.
"""
from __future__ import annotations

import csv
import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("build_traceability_map", ROOT / "scripts" / "build_traceability_map.py")
builder = importlib.util.module_from_spec(spec)
spec.loader.exec_module(builder)

DEFECT_COLUMNS = ["id", "status", "component", "evidence", "solution", "test_method"]
REQUIREMENT_COLUMNS = ["requirement_id", "status", "requirement_summary", "implementation_location", "destination_section",
                       "tests", "expected_evidence"]


def _defect(ident, status, test_method, component="alpha.py", solution="fixed in alpha.py"):
    return {"id": ident, "status": status, "component": component, "evidence": "it broke", "solution": solution,
            "test_method": test_method}


def _requirement(ident, status, tests="", location="alpha.py", evidence=""):
    return {"requirement_id": ident, "status": status, "requirement_summary": "a rule", "implementation_location": location,
            "destination_section": "", "tests": tests, "expected_evidence": evidence}


def _write_csv(path: Path, columns, rows):
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)


@pytest.fixture
def repo(tmp_path):
    """A repository with one module, one test of it, one Deno test, one CI workflow, one script and one document."""
    for folder in ("tests", "scripts", "docs", "supabase/functions/shoir-persistence", ".github/workflows"):
        (tmp_path / folder).mkdir(parents=True)
    (tmp_path / "alpha.py").write_text("def alpha():\n    return 1\n", encoding="utf-8")
    (tmp_path / "beta.py").write_text("def beta():\n    return 2\n", encoding="utf-8")
    (tmp_path / "tests" / "test_alpha.py").write_text("import alpha\n\n\ndef test_alpha_returns_one():\n    assert alpha.alpha() == 1\n", encoding="utf-8")
    (tmp_path / "tests" / "test_beta_import_only.py").write_text("import beta\n\n\ndef test_beta_imports():\n    assert beta.beta() == 2\n", encoding="utf-8")
    (tmp_path / "supabase/functions/shoir-persistence/handler.ts").write_text("export const x = 1;\n", encoding="utf-8")
    (tmp_path / "supabase/functions/shoir-persistence/handler_test.ts").write_text("Deno.test('x', () => {});\n", encoding="utf-8")
    (tmp_path / ".github/workflows/lint.yml").write_text("name: lint\n", encoding="utf-8")
    (tmp_path / "scripts" / "check_it.py").write_text("import sys\nif '--check' in sys.argv:\n    sys.exit(1)\n", encoding="utf-8")
    (tmp_path / "scripts" / "make_logo.py").write_text("print('draws a logo')\n", encoding="utf-8")
    (tmp_path / "tests" / "conftest.py").write_text("# fixtures, not tests\n", encoding="utf-8")
    (tmp_path / "requirements.txt").write_text("streamlit\n", encoding="utf-8")
    (tmp_path / "docs" / "RULES.md").write_text("# rules\n", encoding="utf-8")
    return tmp_path


def _rows(repo, defects=(), requirements=()):
    _write_csv(repo / "gaps.csv", DEFECT_COLUMNS, list(defects))
    _write_csv(repo / "reqs.csv", REQUIREMENT_COLUMNS, list(requirements))
    rows = builder.build(repo, repo / "gaps.csv", repo / "reqs.csv")
    return {(r["register"], r["id"]): r for r in rows}


def test_a_finished_defect_that_names_an_existing_test_file_is_backed(repo):
    row = _rows(repo, [_defect("D-1", "TEST_PASSED", "tests/test_alpha.py")])[("defect", "D-1")]
    assert (row["trace_level"], row["claim_check"], row["named_tests"]) == ("NAMED_TEST", "OK", "tests/test_alpha.py")
    assert row["code_paths"] == "alpha.py"


def test_a_test_function_name_leads_to_the_file_that_defines_it(repo):
    row = _rows(repo, [_defect("D-2", "TEST_PASSED", "test_alpha_returns_one")])[("defect", "D-2")]
    assert (row["trace_level"], row["named_tests"]) == ("NAMED_TEST", "tests/test_alpha.py")


def test_a_finished_defect_with_no_automated_test_is_flagged(repo):
    row = _rows(repo, [_defect("D-3", "TEST_PASSED", "no automated test")])[("defect", "D-3")]
    assert (row["claim_check"], row["named_tests"]) == ("NO_NAMED_TEST", "")


def test_a_test_that_only_imports_the_module_is_shown_but_never_counted(repo):
    row = _rows(repo, [_defect("D-4", "TEST_PASSED", "no automated test", component="beta.py", solution="fixed in beta.py")])[("defect", "D-4")]
    assert row["trace_level"] == "DERIVED_ONLY"
    assert row["derived_tests"] == "tests/test_beta_import_only.py"
    assert row["claim_check"] == "NO_NAMED_TEST"  # An import is not proof.


def test_a_finished_defect_that_names_a_test_that_does_not_exist_is_flagged(repo):
    row = _rows(repo, [_defect("D-5", "TEST_PASSED", "tests/test_alpha.py::test_renamed_away")])[("defect", "D-5")]
    assert (row["claim_check"], row["unresolved"]) == ("UNRESOLVED_REFERENCE", "test_renamed_away")


def test_a_deno_test_file_is_a_test_and_not_the_code_it_checks(repo):
    row = _rows(repo, [_defect("D-6", "IMPLEMENTED", "supabase/functions/shoir-persistence/handler_test.ts (Deno)",
                               component="handler.ts", solution="in handler.ts")])[("defect", "D-6")]
    assert (row["trace_level"], row["claim_check"]) == ("NAMED_TEST", "OK")
    assert row["named_tests"] == "supabase/functions/shoir-persistence/handler_test.ts"
    assert row["code_paths"] == "supabase/functions/shoir-persistence/handler.ts"


def test_a_ci_workflow_or_a_script_named_as_the_check_is_a_script_not_a_test(repo):
    rows = _rows(repo, [_defect("D-7", "TEST_PASSED", "lint.yml runs ruff check ."), _defect("D-8", "TEST_PASSED", "scripts/check_it.py")])
    for ident in ("D-7", "D-8"):  # A workflow, and a script that has a --check mode.
        assert (rows[("defect", ident)]["trace_level"], rows[("defect", ident)]["claim_check"], rows[("defect", ident)]["named_tests"]) \
            == ("NAMED_SCRIPT_ONLY", "OK", "")
    assert rows[("defect", "D-7")]["named_scripts"] == ".github/workflows/lint.yml"


def test_a_row_that_is_not_finished_is_not_judged(repo):
    row = _rows(repo, [_defect("D-9", "OPEN", "no automated test")])[("defect", "D-9")]
    assert row["claim_check"] == "NOT_CLAIMED"


def test_a_document_is_enough_for_a_finished_row_that_names_no_code(repo):
    row = _rows(repo, requirements=[_requirement("R-1", "IMPLEMENTED", tests="not applicable", location="RULES.md")])[("requirement", "R-1")]
    assert (row["trace_level"], row["claim_check"]) == ("NO_TEST_LINK", "DOCUMENT_ONLY")


def test_a_process_rule_is_its_own_level(repo):
    row = _rows(repo, requirements=[_requirement("R-2", "PROCESS_RULE", tests="see expected_evidence", location="RULES.md")])[("requirement", "R-2")]
    assert (row["trace_level"], row["claim_check"]) == ("PROCESS_RULE", "NOT_CLAIMED")


def test_a_row_that_names_no_file_has_no_implementation_pointer(repo):
    row = _rows(repo, requirements=[_requirement("R-3", "IMPLEMENTED", tests="none", location="done in the first session")])[("requirement", "R-3")]
    assert row["trace_level"] == "NO_IMPLEMENTATION_POINTER"
    assert row["claim_check"] == "NO_NAMED_TEST"


def test_text_that_says_there_is_no_test_is_not_backed_by_a_test_name_beside_it(repo):
    rows = _rows(repo, [
        _defect("D-10", "TEST_PASSED", "no automated test; tests/test_alpha.py does not cover this"),
        _defect("D-11", "TEST_PASSED", "no automated test (planned: tests/test_alpha.py)"),
        _defect("D-12", "TEST_PASSED", "tests/test_alpha.py covers it"),
    ])
    assert [rows[("defect", i)]["claim_check"] for i in ("D-10", "D-11", "D-12")] == ["TEXT_DENIES_TEST", "TEXT_DENIES_TEST", "OK"]


def test_a_function_named_beside_a_file_must_be_defined_in_that_file(repo):
    row = _rows(repo, [_defect("D-13", "TEST_PASSED", "tests/test_alpha.py::test_beta_imports")])[("defect", "D-13")]
    assert row["claim_check"] == "UNRESOLVED_REFERENCE"
    assert row["unresolved"] == "test_beta_imports (not in tests/test_alpha.py)"
    ok = _rows(repo, [_defect("D-14", "TEST_PASSED", "tests/test_alpha.py::test_alpha_returns_one")])[("defect", "D-14")]
    assert (ok["claim_check"], ok["unresolved"]) == ("OK", "")


def test_a_test_helper_is_not_a_test_and_a_script_without_a_check_mode_cannot_back_a_row(repo):
    rows = _rows(repo, [_defect("D-15", "TEST_PASSED", "tests/conftest.py"), _defect("D-16", "TEST_PASSED", "scripts/make_logo.py")])
    assert (rows[("defect", "D-15")]["named_tests"], rows[("defect", "D-15")]["claim_check"]) == ("", "NO_NAMED_TEST")
    assert rows[("defect", "D-16")]["claim_check"] == "SCRIPT_WITHOUT_CHECK_MODE"
    assert rows[("defect", "D-16")]["named_scripts"] == "scripts/make_logo.py"  # Shown, and not counted.


def test_a_finished_row_that_rests_on_a_document_alone_is_listed_in_the_summary(repo):
    rows = _rows(repo, requirements=[_requirement("R-5", "IMPLEMENTED", tests="not applicable", location="RULES.md")])
    summary = builder.render_summary(list(rows.values()))
    assert "## Finished with a document as the only evidence (1)" in summary
    assert "| requirement | R-5 | IMPLEMENTED | docs/RULES.md |" in summary
    assert "no test applies" not in summary


def test_a_name_with_a_file_type_outside_the_code_list_is_resolved_and_not_dropped(repo):
    row = _rows(repo, requirements=[_requirement("R-6", "IMPLEMENTED", tests="none", location="requirements.txt")])[("requirement", "R-6")]
    assert row["doc_paths"] == "requirements.txt" and row["unresolved"] == ""


def test_a_file_with_no_extension_is_resolved_when_it_exists_and_listed_as_unresolved_when_it_does_not(repo):
    (repo / "Dockerfile").write_text("FROM python:3.13\n", encoding="utf-8")
    rows = _rows(repo, requirements=[_requirement("R-7", "IMPLEMENTED", tests="none", location="Dockerfile"),
                                     _requirement("R-8", "IMPLEMENTED", tests="none", location="Makefile")])
    assert (rows[("requirement", "R-7")]["doc_paths"], rows[("requirement", "R-7")]["unresolved"]) == ("Dockerfile", "")
    assert (rows[("requirement", "R-8")]["doc_paths"], rows[("requirement", "R-8")]["unresolved"]) == ("", "Makefile")


def test_adding_an_unrelated_test_file_does_not_make_the_stored_map_out_of_date(repo):
    """The level of a row that no test names falls to DERIVED_ONLY or NO_TEST_LINK by which test files exist; that is not drift."""
    defects = [_defect("D-17", "TEST_PASSED", "no automated test", component="RULES.md", solution="in RULES.md"),
               _defect("V11-15", "OPEN", "tests/test_alpha.py"), _defect("V11-16", "OPEN", "tests/test_alpha.py")]  # The two the check requires.
    _write_csv(repo / "gaps.csv", DEFECT_COLUMNS, defects)
    _write_csv(repo / "reqs.csv", REQUIREMENT_COLUMNS, [])
    before = builder.build(repo, repo / "gaps.csv", repo / "reqs.csv")
    assert before[0]["id"] == "D-17" and before[0]["trace_level"] == "NO_TEST_LINK"
    (repo / "tests" / "test_reads_the_rules.py").write_text('from pathlib import Path\n\n\ndef test_x():\n    assert Path("docs/RULES.md")\n', encoding="utf-8")
    after = builder.build(repo, repo / "gaps.csv", repo / "reqs.csv")
    assert after[0]["id"] == "D-17" and after[0]["trace_level"] == "DERIVED_ONLY"
    gaps, reqs = builder.read(repo / "gaps.csv"), builder.read(repo / "reqs.csv")
    assert builder.problems(after, [dict(r) for r in before], gaps, reqs) == []
    # The stored summary is not out of date either, though two of its lines now differ.
    assert builder.render_summary(before) != builder.render_summary(after)
    assert builder.summary_is_current(builder.render_summary(before), after)
    # A change that is drift still counts: the named test of a row changing.
    stale = [dict(r) for r in before]
    stale[0]["claim_check"] = "OK"
    assert builder.problems(after, stale, gaps, reqs) == ["D-17: column claim_check is out of date; run --write"]
    assert not builder.summary_is_current(builder.render_summary(before), [{**r, "claim_check": "NO_NAMED_TEST"} for r in after])


def test_problems_finds_a_missing_row_a_stale_column_and_the_two_required_defects(repo):
    defects = [_defect("V11-15", "TEST_PASSED", "tests/test_alpha.py"), _defect("V11-16", "TEST_PASSED", "tests/test_alpha.py")]
    _write_csv(repo / "gaps.csv", DEFECT_COLUMNS, defects)
    _write_csv(repo / "reqs.csv", REQUIREMENT_COLUMNS, [_requirement("R-4", "IMPLEMENTED", tests="tests/test_alpha.py")])
    rows = builder.build(repo, repo / "gaps.csv", repo / "reqs.csv")
    gaps, reqs = builder.read(repo / "gaps.csv"), builder.read(repo / "reqs.csv")
    assert builder.problems(rows, [dict(r) for r in rows], gaps, reqs) == []

    assert builder.problems(rows, [dict(r) for r in rows][:-1], gaps, reqs) == [
        "TRACEABILITY_MAP.csv does not list the same rows, in the same order; run --write"]

    stale = [dict(r) for r in rows]
    stale[0]["named_tests"] = "tests/test_somewhere_else.py"
    assert builder.problems(rows, stale, gaps, reqs) == ["R-4: column named_tests is out of date; run --write"]

    one_gone = [d for d in gaps if d["id"] != "V11-16"]
    assert "defect V11-16 is not in the map" in builder.problems([r for r in rows if r["id"] != "V11-16"], [], one_gone, reqs)


# --- the real registers ------------------------------------------------------------------------------


def test_the_stored_map_agrees_with_the_registers_and_the_files():
    rows = builder.build()
    stored = builder.read(builder.MAP_CSV)
    found = builder.problems(rows, stored, builder.read(builder.GAP_CSV), builder.read(builder.REQ_CSV))
    assert found == []
    assert builder.summary_is_current(builder.MAP_MD.read_text(encoding="utf-8"), rows)


def test_every_requirement_and_every_defect_has_exactly_one_row():
    reqs, gaps = builder.read(builder.REQ_CSV), builder.read(builder.GAP_CSV)
    stored = builder.read(builder.MAP_CSV)
    assert (len(reqs), len(gaps)) == (329, 316)
    assert sorted(r["id"] for r in stored if r["register"] == "requirement") == sorted(r["requirement_id"] for r in reqs)
    assert sorted(r["id"] for r in stored if r["register"] == "defect") == sorted(g["id"] for g in gaps)
    assert len({(r["register"], r["id"]) for r in stored}) == len(stored) == 645


def test_every_link_in_the_stored_map_is_a_file_that_exists():
    missing = []
    for row in builder.read(builder.MAP_CSV):
        for column in ("code_paths", "doc_paths", "named_tests", "named_scripts"):
            for path in filter(None, (p.strip() for p in row[column].split(";"))):
                if not (ROOT / path).is_file():
                    missing.append((row["id"], column, path))
    assert missing == []


# The cases below come from the independent review of e0d44164 (finding E2). Each row is finished (TEST_PASSED) and names its check in
# ``test_method``; the second column is what the map must say. The fixture files are written here, so the cases do not depend on the
# stored registers.
def _review_repo(repo):
    (repo / "tests" / "test_alpha.py").write_text("import alpha\n\n\ndef test_one():\n    assert alpha.alpha() == 1\n", encoding="utf-8")
    (repo / "tests" / "test_beta.py").write_text("import beta\n\n\ndef test_beta_only():\n    assert beta.beta() == 2\n", encoding="utf-8")
    (repo / "scripts" / "gen.py").write_text("# git diff --check is not used here\nprint(1)\n", encoding="utf-8")
    (repo / "scripts" / "plant_x.py").write_text("print(1)\n", encoding="utf-8")
    (repo / "scripts" / "plant_real.py").write_text("import sys\n\nif sys.argv[1:] != ['--ok']:\n    sys.exit(1)\n", encoding="utf-8")
    (repo / "scripts" / "check_prefix.py").write_text(
        "import sys\n\nif any(a.startswith('--check=') for a in sys.argv[1:]):\n    sys.exit(2)\n", encoding="utf-8")
    (repo / "scripts" / "check_real.py").write_text(
        "import argparse\nimport sys\n\np = argparse.ArgumentParser()\np.add_argument('--check', action='store_true')\n"
        "if p.parse_args().check:\n    sys.exit(1)\n", encoding="utf-8")
    return repo


REVIEW_CASES = [
    ("not automated; see tests/test_beta.py", "TEXT_DENIES_TEST"),
    ("no test; tests/test_alpha.py is unrelated", "TEXT_DENIES_TEST"),
    ("tests/test_alpha.py to be written", "TEXT_DENIES_TEST"),
    ("manual check only (tests/test_alpha.py tests something else)", "TEXT_DENIES_TEST"),
    ("No automated tests; tests/test_alpha.py", "TEXT_DENIES_TEST"),
    ("no automated  test tests/test_alpha.py", "TEXT_DENIES_TEST"),
    ("tests/test_alpha.py checks the planned dates", "OK"),
    ("tests/test_alpha.py::test_one", "OK"),
    ("tests/test_alpha.py: test_one, test_beta_only", "UNRESOLVED_REFERENCE"),
    ("test_alpha.py::test_beta_only", "UNRESOLVED_REFERENCE"),
    ("tests/test_alpha.py::TestX::test_beta_only", "UNRESOLVED_REFERENCE"),
    ("`tests/test_alpha.py` `test_beta_only`", "UNRESOLVED_REFERENCE"),
    ("tests/test_alpha.py (test_one) and tests/test_beta.py (test_beta_only)", "OK"),
    ("scripts/gen.py", "SCRIPT_WITHOUT_CHECK_MODE"),
    ("scripts/plant_x.py", "SCRIPT_WITHOUT_CHECK_MODE"),
    ("scripts/check_real.py", "OK"),
    ("scripts/plant_real.py", "OK"),
]


# Independent review of a2eef4a0: wordings that still passed, and wordings that were flagged though they deny nothing.
REVIEW_CASES += [
    ("untested; tests/test_alpha.py", "TEXT_DENIES_TEST"),
    ("tests/test_alpha.py: no unit test of this", "TEXT_DENIES_TEST"),
    ("tests/test_alpha.py does not test this", "TEXT_DENIES_TEST"),
    ("tests/test_alpha.py does not cover this", "TEXT_DENIES_TEST"),
    ("tests/test_alpha.py; no test failed", "OK"),
    ("tests/test_alpha.py; no tests skipped", "OK"),
    ("scripts/check_prefix.py", "OK"),
    ("tests/test_alpha.py; lacks a test of the failure case", "TEXT_DENIES_TEST"),
    ("tests/test_alpha.py, without a test for this row", "TEXT_DENIES_TEST"),
    ("tests/test_alpha.py (test missing)", "TEXT_DENIES_TEST"),
    ("tests/test_alpha.py doesn't cover it", "TEXT_DENIES_TEST"),
    ("tests/test_alpha.py; a test without a fixture is also shown", "OK"),
    # Independent review of eb1c700e: ordinary wording that is not a denial, and denials in other words.
    ("tests/test_alpha.py tests missing values", "OK"),
    ("tests/test_alpha.py; a test missing its unit is refused", "OK"),
    ("tests/test_alpha.py; runs without a test database", "OK"),
    ("tests/test_alpha.py; works without test data", "OK"),
    ("tests/test_alpha.py; untested input is refused", "OK"),
    ("tests/test_alpha.py; no tests were skipped", "OK"),
    ("tests/test_alpha.py; no regression test of this", "TEXT_DENIES_TEST"),
    ("tests/test_alpha.py; no end-to-end test", "TEXT_DENIES_TEST"),
    ("tests/test_alpha.py; no automated unit test", "TEXT_DENIES_TEST"),
    ("tests/test_alpha.py (missing test)", "TEXT_DENIES_TEST"),
    ("tests/test_alpha.py; the failure path isn't tested", "TEXT_DENIES_TEST"),
    ("tests/test_alpha.py; does not yet test the failure path", "TEXT_DENIES_TEST"),
    ("tests/test_alpha.py; did not cover it", "TEXT_DENIES_TEST"),
    ("tests/test_alpha.py; cannot test it here", "TEXT_DENIES_TEST"),
    ("tests/test_alpha.py doesn\u2019t cover it", "TEXT_DENIES_TEST"),
]

# Independent review of b13ba188: denials that the exceptions let through, and two ordinary phrases that were flagged.
REVIEW_CASES += [
    ("tests/test_alpha.py; test missing for the failure path", "TEXT_DENIES_TEST"),
    ("tests/test_alpha.py; tests missing for import", "TEXT_DENIES_TEST"),
    ("tests/test_alpha.py; tests are missing for import", "TEXT_DENIES_TEST"),
    ("tests/test_alpha.py; untested cases: import, export", "TEXT_DENIES_TEST"),
    ("tests/test_alpha.py; untested paths remain", "TEXT_DENIES_TEST"),
    ("tests/test_alpha.py; untested data path", "TEXT_DENIES_TEST"),
    ("tests/test_alpha.py; without a test file", "TEXT_DENIES_TEST"),
    ("tests/test_alpha.py; without any test files", "TEXT_DENIES_TEST"),
    ("tests/test_alpha.py; lacks a test file", "TEXT_DENIES_TEST"),
    ("tests/test_alpha.py; no test database needed", "OK"),
    ("tests/test_alpha.py; no test accounts are used", "OK"),
]

# Independent review of 79451d72: "no test <word>" is ordinary only when it goes on to say nothing is needed or used.
REVIEW_CASES += [
    ("tests/test_alpha.py; no test environment exists", "TEXT_DENIES_TEST"),
    ("tests/test_alpha.py; no test server, so not run", "TEXT_DENIES_TEST"),
    ("tests/test_alpha.py; no test data for this", "TEXT_DENIES_TEST"),
    ("tests/test_alpha.py; no test fixture covers it", "TEXT_DENIES_TEST"),
    ("tests/test_alpha.py; no test db available", "TEXT_DENIES_TEST"),
    ("tests/test_alpha.py; no test user journey", "TEXT_DENIES_TEST"),
    ("tests/test_alpha.py; no test data is required", "OK"),
]


@pytest.mark.parametrize(("test_method", "expected"), REVIEW_CASES)
def test_the_map_gives_the_claim_check_the_review_asked_for(repo, test_method, expected):
    _review_repo(repo)
    row = _rows(repo, [_defect("D-90", "TEST_PASSED", test_method)])[("defect", "D-90")]
    assert row["claim_check"] == expected, (test_method, row["claim_check"], row["unresolved"], row["named_scripts"])
