"""Contract tests for the frozen B/C/D adapter specification.

These tests validate the source-task fixture and its conservative admission
status. They do NOT claim semantic equivalence with Popper.
"""

import json
import pathlib


FIXTURE = (
    pathlib.Path(__file__).resolve().parents[1]
    / "benchmarks"
    / "popper_adapter"
    / "bcd_source_cases.json"
)


def _load_data():
    with FIXTURE.open(encoding="utf-8") as fixture_file:
        return json.load(fixture_file)


def test_schema_and_source_identity_are_pinned():
    data = _load_data()
    assert data["schema_version"] == "0.1.0"
    assert data["source"]["version"] == "2.3.1"
    assert data["source"]["relation"] == {"name": "E", "arity": 2}
    assert data["source"]["variables"] == ["x", "y", "z"]


def test_source_search_bounds_are_explicit():
    data = _load_data()
    grammar = data["source"]["candidate_grammar"]
    assert grammar["body_literals_min"] == 1
    assert grammar["body_literals_max"] == 2
    assert grammar["head_literals"] == 1
    assert grammar["polarity"] == "positive_only"
    assert grammar["functions"] is False
    assert grammar["constants"] is False
    assert grammar["recursion"] is False
    bounds = data["source"]["model_bounds"]
    assert bounds["primary_domain_sizes"] == [1, 2, 3]
    assert bounds["independent_recheck_domain_sizes"] == [4]


def test_b_c_d_premises_match_the_source_definitions():
    data = _load_data()
    cases = {case["id"]: case for case in data["cases"]}
    assert set(cases) == {"B", "C", "D"}
    assert cases["B"]["label"] == "trans"
    assert cases["B"]["premises"] == [
        {"body": [["x", "y"], ["y", "z"]], "head": ["x", "z"]}
    ]
    assert cases["C"]["label"] == "sym"
    assert cases["C"]["premises"] == [{"body": [["x", "y"]], "head": ["y", "x"]}]
    assert cases["D"]["label"] == "cyclic"
    assert cases["D"]["premises"] == [
        {"body": [["x", "y"], ["y", "z"]], "head": ["z", "x"]}
    ]


def test_bounded_reference_sizes_are_not_misreported():
    data = _load_data()
    cases = {case["id"]: case for case in data["cases"]}
    assert {
        key: cases[key]["bounded_reference_size"] for key in ("B", "C", "D")
    } == {"B": 1, "C": 0, "D": 5}
    assert cases["C"]["recall"] is None
    assert "empty bounded reference" in cases["C"]["note"]


def test_direct_translation_is_not_comparable_until_equivalence_is_proven():
    data = _load_data()
    for case in data["cases"]:
        assert case["popper_direct_translation"] == "not_comparable"


def test_prior_simulation_is_not_a_popper_comparison():
    data = _load_data()
    boundary = data["evidence_boundary"]
    assert boundary["reference_is_bounded_not_unbounded_truth"] is True
    assert boundary["proposer_in_prior_run"] == "SimulatedProposer"
    assert boundary["prior_run_is_popper_comparison"] is False
