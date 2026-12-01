"""Tests for the independent finite-model E/2 semantic checker."""

from benchmarks.popper_adapter.semantic_checker import (
    check_entailment,
    check_source_recheck,
)


def rule(body, head):
    return {"body": body, "head": head}


def test_identity_rule_is_valid_with_empty_premise_theory():
    result = check_entailment([], rule([["x", "y"]], ["x", "y"]))
    assert result["status"] == "valid_bounded"
    assert result["domain_sizes"] == [1, 2, 3]
    assert result["premise_models_examined"] == 1 + 16 + 512


def test_symmetry_does_not_follow_from_empty_premises():
    result = check_entailment([], rule([["x", "y"]], ["y", "x"]), domain_sizes=(2,))
    assert result["status"] == "invalid_bounded"
    assert result["domain_size"] == 2
    assert result["relation"] == [[0, 1]]
    assert result["counterexample_assignment"] == {"x": 0, "y": 1}


def test_symmetry_follows_from_symmetry_premise():
    symmetry = rule([["x", "y"]], ["y", "x"])
    result = check_entailment([symmetry], symmetry, domain_sizes=(1, 2, 3))
    assert result["status"] == "valid_bounded"


def test_transitivity_is_not_implied_by_symmetry():
    symmetry = rule([["x", "y"]], ["y", "x"])
    transitivity = rule([["x", "y"], ["y", "z"]], ["x", "z"])
    result = check_entailment([symmetry], transitivity, domain_sizes=(3,))
    assert result["status"] == "invalid_bounded"
    assert result["domain_size"] == 3


def test_empty_target_body_is_invalid():
    result = check_entailment([], rule([], ["x", "y"]))
    assert result["status"] == "invalid"


def test_empty_target_head_is_invalid():
    result = check_entailment([], {"body": [["x", "y"]], "head": []})
    assert result["status"] == "invalid"


def test_unknown_variable_is_not_comparable_not_silently_accepted():
    result = check_entailment([], rule([["x", "w"]], ["x", "x"]))
    assert result["status"] == "not_comparable"


def test_constants_are_not_comparable():
    result = check_entailment([], rule([["x", "a"]], ["x", "x"]))
    assert result["status"] == "not_comparable"


def test_duplicate_body_atoms_are_semantically_evaluated():
    duplicated = rule([["x", "y"], ["x", "y"]], ["x", "y"])
    result = check_entailment([], duplicated, domain_sizes=(2,))
    assert result["status"] == "valid_bounded"


def test_head_only_variable_is_universally_assigned():
    result = check_entailment([], rule([["x", "x"]], ["x", "y"]), domain_sizes=(2,))
    assert result["status"] == "invalid_bounded"
    assert result["counterexample_assignment"]["y"] in (0, 1)


def test_domain_four_recheck_is_separate_and_bounded():
    identity = rule([["x", "y"]], ["x", "y"])
    result = check_source_recheck([], identity)
    assert result["status"] == "valid_bounded"
    assert result["primary"]["domain_sizes"] == [1, 2, 3]
    assert result["independent_recheck"]["domain_sizes"] == [4]
    assert result["independent_recheck"]["interpretations_examined"] == 65536


def test_rejects_invalid_domain_size():
    result = check_entailment([], rule([["x", "y"]], ["x", "y"]), domain_sizes=(5,))
    assert result["status"] == "invalid"
