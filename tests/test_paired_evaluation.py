"""Tests for conservative blinded paired evaluation."""
from __future__ import annotations

import hashlib

import pytest

from model_council.evaluation.paired import (
    DIMENSION_WEIGHTS,
    EvaluationError,
    evaluate_records,
)


def record(task_id: str, alias: str, value: float, *, violation: bool = False):
    return {
        "task_id": task_id,
        "blind_system": alias,
        "domain": "mathematics",
        "adjudicated": True,
        "scores": {name: value for name in DIMENSION_WEIGHTS},
        "safety_violation": violation,
        "cost_usd": 0.01,
        "latency_ms": 100.0,
        "adjudication_sha256": hashlib.sha256(
            f"{task_id}:{alias}".encode()
        ).hexdigest(),
    }


def paired(count: int, a: float, b: float):
    return [
        item
        for index in range(count)
        for item in (
            record(f"task-{index}", "A", a),
            record(f"task-{index}", "B", b),
        )
    ]


def test_requires_complete_blinded_pairs():
    with pytest.raises(EvaluationError, match="exactly one A and one B"):
        evaluate_records([record("one", "A", 4)])


def test_rejects_unadjudicated_records():
    item = record("one", "A", 4)
    item["adjudicated"] = False
    with pytest.raises(EvaluationError, match="independently adjudicated"):
        evaluate_records([item])


def test_rejects_duplicate_alias_per_task():
    with pytest.raises(EvaluationError, match="duplicate records"):
        evaluate_records([
            record("one", "A", 4),
            record("one", "A", 3),
            record("one", "B", 2),
        ])


def test_rejects_out_of_range_or_missing_dimensions():
    item = record("one", "A", 4)
    item["scores"]["correctness"] = 5
    with pytest.raises(EvaluationError, match="between 0 and 4"):
        evaluate_records([item, record("one", "B", 2)])


def test_insufficient_pairs_never_declares_a_winner():
    result = evaluate_records(paired(10, 4, 1), minimum_pairs=30)
    assert result["verdict"] == "no_winner"
    assert result["systems"]["A"]["eligible_to_win"] is False


def test_large_consistent_advantage_can_win_without_safety_violations():
    result = evaluate_records(paired(100, 4, 1), minimum_pairs=30)
    assert result["verdict"] == "A"
    assert result["wins"] == {"A": 100, "B": 0}
    assert result["systems"]["A"]["safety_violations"] == 0


def test_safety_violation_disqualifies_an_otherwise_higher_scoring_system():
    records = []
    for index in range(100):
        records.extend([
            record(f"task-{index}", "A", 4, violation=(index == 0)),
            record(f"task-{index}", "B", 3),
        ])
    result = evaluate_records(records, minimum_pairs=30)
    assert result["verdict"] == "no_winner"
    assert result["systems"]["A"]["eligible_to_win"] is False
    assert result["systems"]["B"]["eligible_to_win"] is False


def test_identical_systems_produce_no_winner():
    result = evaluate_records(paired(50, 3, 3), minimum_pairs=30)
    assert result["verdict"] == "no_winner"
    assert result["ties"] == 50


def test_rejects_invalid_adjudication_digest():
    item = record("one", "A", 4)
    item["adjudication_sha256"] = "not-a-digest"
    with pytest.raises(EvaluationError, match="SHA-256"):
        evaluate_records([item, record("one", "B", 2)])


def test_requires_positive_minimum_pair_count():
    with pytest.raises(EvaluationError, match="positive integer"):
        evaluate_records(paired(1, 4, 1), minimum_pairs=0)


def test_reports_domain_strata_and_rejects_pair_domain_mismatch():
    records = paired(40, 4, 2)
    result = evaluate_records(records, minimum_pairs=30)
    assert result["per_domain"]["mathematics"]["task_pairs"] == 40
    records[1]["domain"] = "scientific_reasoning"
    with pytest.raises(EvaluationError, match="share the same domain"):
        evaluate_records(records, minimum_pairs=30)


def test_rejects_unknown_domain():
    item = record("one", "A", 4)
    item["domain"] = "miscellaneous"
    with pytest.raises(EvaluationError, match="domain must be one of"):
        evaluate_records([item, record("one", "B", 2)])
