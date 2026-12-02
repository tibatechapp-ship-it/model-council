"""Tests for the domain-size-2 source-side candidate audit."""
from benchmarks.popper_adapter.domain2_candidate_audit import (
    WORLD_COUNT,
    audit_case,
    candidate_universe,
)


def test_frozen_candidate_universe_contains_56_alpha_canonical_rules():
    candidates = candidate_universe()
    assert len(candidates) == 56
    assert len(set(candidates)) == 56


def test_each_bcd_case_audits_all_56_candidates_without_calling_popper():
    for case_id in ("B", "C", "D"):
        report = audit_case(case_id)
        assert report["candidate_count"] == 56
        assert report["all_candidates_checked"] is True
        assert report["worlds_in_domain"] == WORLD_COUNT == 16
        assert report["popper_invoked"] is False
        assert report["checker_verdicts_supplied_to_popper"] is False
        assert report["valid_bounded_count"] + report["invalid_bounded_count"] == 56


def test_valid_candidates_exhaust_all_16_worlds_and_invalid_have_witnesses():
    for case_id in ("B", "C", "D"):
        report = audit_case(case_id)
        for row in report["rows"]:
            if row["verdict"] == "valid_bounded":
                assert row["exhausted_all_16_worlds"] is True
                assert row["interpretations_examined"] == 16
                assert row["counterexample"] is None
            else:
                assert row["exhausted_all_16_worlds"] is False
                assert row["counterexample"] is not None
                assert len(row["counterexample"]["relation"]) >= 0
                assert row["interpretations_examined"] <= 16


def test_candidate_ids_are_stable_and_unique_per_case():
    report = audit_case("B")
    ids = [row["candidate_id"] for row in report["rows"]]
    assert ids[0] == "B-001"
    assert ids[-1] == "B-056"
    assert len(set(ids)) == 56

def test_frozen_grammar_has_25_candidates_with_head_only_variables():
    candidates = candidate_universe()
    head_only_count = sum(
        bool(set(head) - {variable for atom in body for variable in atom})
        for body, head in candidates
    )
    assert head_only_count == 25


def test_frozen_candidate_universe_excludes_head_in_body_identity_rules():
    candidates = candidate_universe()
    assert all(head not in body for body, head in candidates)
