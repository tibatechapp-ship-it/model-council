"""Tests for the finite world-indexed ILP semantic reformulation."""
from benchmarks.popper_adapter.domain2_candidate_audit import candidate_universe
from benchmarks.popper_adapter.world_indexed_encoding import (
    audit_all_cases,
    audit_case,
    build_world_indexed_task,
    evaluate_candidate_on_task,
    map_source_candidate,
)


def test_world_indexed_mapping_is_injective_and_matches_all_56_candidates():
    report = audit_all_cases()
    assert report["all_cases_agree"] is True
    for case_report in report["cases"]:
        assert case_report["candidate_count"] == 56
        assert case_report["mapped_candidate_count"] == 56
        assert case_report["mapping_is_injective"] is True
        assert case_report["all_56_candidate_verdicts_agree"] is True
        assert case_report["all_positive_anchors_covered"] is True
        assert case_report["popper_invoked"] is False
        assert case_report["popper_parser_verified"] is False
        assert case_report["popper_hypothesis_enumeration_verified"] is False


def test_anchor_only_positive_labels_do_not_impose_relation_equality():
    candidates = candidate_universe()
    transitivity = next(
        candidate
        for candidate in candidates
        if candidate == (
            (("x", "y"), ("y", "z")),
            ("x", "z"),
        )
    )
    task = build_world_indexed_task("B", "distinct")
    one_edge_world = next(
        world for world in task["worlds"]
        if world["domain_size"] == 2 and world["edges"] == frozenset({(0, 1)})
    )
    # Transitivity is valid in this one-edge world, but it does not derive
    # the already-present edge (0,1), because no two-edge path exists.
    assert evaluate_candidate_on_task(transitivity, task)["accepted"] is True
    assert (one_edge_world["world_id"], 0, 1) not in task["positive_examples"]
    assert (one_edge_world["world_id"], 0, 1) not in task["negative_examples"]


def test_diagonal_head_task_catches_a_real_counterexample():
    candidates = candidate_universe()
    rule = next(
        candidate
        for candidate in candidates
        if candidate == ((("x", "y"),), ("x", "x"))
    )
    task = build_world_indexed_task("C", "diagonal")
    result = evaluate_candidate_on_task(rule, task)
    assert result["accepted"] is False
    assert result["negative_counterexample"] is not None


def test_mapping_handles_diagonal_atoms_and_head_only_variables():
    candidates = candidate_universe()
    rule = next(
        candidate
        for candidate in candidates
        if candidate == ((("x", "x"),), ("x", "y"))
    )
    mapped = map_source_candidate(rule)
    assert mapped["head_pattern"] == "distinct"
    assert mapped["head"] == ("target", ("W", "X", "Y"))
    assert mapped["body"] == (("edge_diag", ("W", "X")),)
    assert mapped["requires_non_datalog"] is True


def test_worlds_use_domain_qualified_node_constants_and_diagonal_bk():
    task = build_world_indexed_task("B", "distinct")
    all_nodes = {
        node
        for world in task["worlds"]
        for node in world["nodes"]
    }
    assert len(all_nodes) == sum({world["domain_size"] for world in task["worlds"]})
    assert task["node_constants_are_domain_qualified"] is True
    assert task["same_world_variable_required"] is True
    assert all(
        node_left.startswith(f"d{int(world_id[1])}_n")
        and node_right.startswith(f"d{int(world_id[1])}_n")
        for world_id, node_left, node_right in task["background_edge_facts"]
    )
    assert all(
        any(
            edge_world == world_id
            and edge_left == node
            and edge_right == node
            for edge_world, edge_left, edge_right in task["background_edge_facts"]
        )
        for world_id, node in task["background_edge_diagonal_facts"]
    )
