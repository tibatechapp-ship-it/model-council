"""Tests for conservative blinded paired evaluation."""
from __future__ import annotations

import hashlib
import json
import statistics
from pathlib import Path

import pytest

from model_council.evaluation.paired import (
    DIMENSION_WEIGHTS,
    DOMAINS,
    EvaluationError,
    evaluate_jsonl,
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


def evaluate_math(records, **kwargs):
    kwargs.setdefault("required_domains", {"mathematics"})
    return evaluate_records(records, **kwargs)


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
        evaluate_math([record("one", "A", 4)])


def test_rejects_unadjudicated_records():
    item = record("one", "A", 4)
    item["adjudicated"] = False
    with pytest.raises(EvaluationError, match="independently adjudicated"):
        evaluate_math([item])


def test_rejects_duplicate_alias_per_task():
    with pytest.raises(EvaluationError, match="duplicate records"):
        evaluate_math([
            record("one", "A", 4),
            record("one", "A", 3),
            record("one", "B", 2),
        ])


def test_rejects_out_of_range_or_missing_dimensions():
    item = record("one", "A", 4)
    item["scores"]["correctness"] = 5
    with pytest.raises(EvaluationError, match="between 0 and 4"):
        evaluate_math([item, record("one", "B", 2)])


def test_insufficient_pairs_never_declares_a_winner():
    result = evaluate_math(paired(10, 4, 1), minimum_pairs=30)
    assert result["verdict"] == "no_winner"
    assert result["systems"]["A"]["eligible_to_win"] is False


def test_large_consistent_advantage_can_win_without_safety_violations():
    result = evaluate_math(paired(100, 4, 1), minimum_pairs=30)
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
    result = evaluate_math(records, minimum_pairs=30)
    assert result["verdict"] == "no_winner"
    assert result["systems"]["A"]["eligible_to_win"] is False
    assert result["systems"]["B"]["eligible_to_win"] is False


def test_identical_systems_produce_no_winner():
    result = evaluate_math(paired(50, 3, 3), minimum_pairs=30)
    assert result["verdict"] == "no_winner"
    assert result["ties"] == 50


def test_rejects_invalid_adjudication_digest():
    item = record("one", "A", 4)
    item["adjudication_sha256"] = "not-a-digest"
    with pytest.raises(EvaluationError, match="SHA-256"):
        evaluate_math([item, record("one", "B", 2)])


def test_requires_positive_minimum_pair_count():
    with pytest.raises(EvaluationError, match="positive integer"):
        evaluate_math(paired(1, 4, 1), minimum_pairs=0)


def test_reports_domain_strata_and_rejects_pair_domain_mismatch():
    records = paired(40, 4, 2)
    result = evaluate_math(records, minimum_pairs=30)
    assert result["per_domain"]["mathematics"]["task_pairs"] == 40
    records[1]["domain"] = "scientific_reasoning"
    with pytest.raises(EvaluationError, match="share the same domain"):
        evaluate_math(records, minimum_pairs=30)


def test_rejects_unknown_domain():
    item = record("one", "A", 4)
    item["domain"] = "miscellaneous"
    with pytest.raises(EvaluationError, match="domain must be one of"):
        evaluate_math([item, record("one", "B", 2)])


def test_frontier_suite_catalogue_is_well_formed_and_uses_supported_domains():
    root = Path(__file__).resolve().parents[1]
    catalogue = json.loads(
        (root / "benchmarks" / "frontier-suite.json").read_text(encoding="utf-8")
    )
    assert catalogue["schema_version"] == 1
    assert catalogue["status"] == "catalogue_only_not_yet_run"
    assert catalogue["benchmark_groups"]
    for group in catalogue["benchmark_groups"]:
        assert group["domain"] in DOMAINS
        assert group["benchmarks"]
        for benchmark in group["benchmarks"]:
            assert benchmark["name"]
            assert benchmark["version"]
            assert benchmark["purpose"]
            assert benchmark["scoring"]


def test_overall_win_requires_every_required_domain_to_be_covered():
    result = evaluate_records(
        paired(40, 4, 1),
        minimum_pairs=30,
        minimum_pairs_per_domain=10,
    )
    assert result["domain_verdicts"]["mathematics"] == "A"
    assert result["verdict"] == "no_winner"
    assert result["domain_verdicts"]["scientific_reasoning"] == "no_winner"


def test_scoped_domain_result_is_explicit_and_can_be_decided():
    result = evaluate_math(
        paired(40, 4, 1),
        minimum_pairs=30,
        minimum_pairs_per_domain=10,
        required_domains={"mathematics"},
    )
    assert result["required_domains"] == ["mathematics"]
    assert result["verdict"] == "A"
    assert result["familywise_domain_count"] == 1
    assert result["familywise_method"] == "bonferroni_one_sided_wilson"
    assert result["familywise_hypothesis_count"] == 2
    assert result["familywise_wilson_z"] == round(
        statistics.NormalDist().inv_cdf(1 - 0.05 / 2), 8
    )


def test_familywise_correction_blocks_unadjusted_multi_domain_false_positive():
    domains = sorted(DOMAINS)
    records = []
    for domain in domains:
        for index in range(30):
            a_wins = index < 22
            records.extend([
                {**record(f"{domain}-{index}", "A", 4 if a_wins else 1),
                 "domain": domain},
                {**record(f"{domain}-{index}", "B", 1 if a_wins else 4),
                 "domain": domain},
            ])

    scoped = evaluate_records(
        [item for item in records if item["domain"] == "mathematics"],
        minimum_pairs=30,
        minimum_pairs_per_domain=10,
        required_domains={"mathematics"},
    )
    broad = evaluate_records(
        records,
        minimum_pairs=30,
        minimum_pairs_per_domain=10,
        required_domains=domains,
    )

    assert scoped["verdict"] == "A"
    assert broad["verdict"] == "no_winner"
    assert broad["familywise_domain_count"] == len(domains)
    assert broad["familywise_hypothesis_count"] == 2 * len(domains)
    assert broad["familywise_wilson_z"] == round(
        statistics.NormalDist().inv_cdf(1 - 0.05 / (2 * len(domains))), 8
    )
    assert (
        broad["per_domain"]["mathematics"]["win_rate_lower_familywise"]["A"]
        < scoped["per_domain"]["mathematics"]["win_rate_lower_familywise"]["A"]
    )



def test_requires_positive_minimum_pairs_per_domain():
    with pytest.raises(EvaluationError, match="minimum_pairs_per_domain"):
        evaluate_math(paired(10, 4, 1), minimum_pairs_per_domain=0)


def test_rejects_empty_or_unknown_required_domain_set():
    with pytest.raises(EvaluationError, match="required_domains"):
        evaluate_records(paired(40, 4, 1), required_domains=set())
    with pytest.raises(EvaluationError, match="required_domains"):
        evaluate_records(paired(40, 4, 1), required_domains={"unknown"})


def test_jsonl_rejects_duplicate_object_keys_at_any_depth(tmp_path):
    path = tmp_path / "ambiguous.jsonl"
    path.write_text(
        '{"task_id":"first","task_id":"shadowed"}\n',
        encoding="utf-8",
    )
    with pytest.raises(EvaluationError, match="duplicate JSON object key"):
        evaluate_jsonl(path, required_domains={"mathematics"})

    nested = tmp_path / "ambiguous-nested.jsonl"
    nested.write_text(
        '{"task_id":"first","scores":{"correctness":4,"correctness":0}}\n',
        encoding="utf-8",
    )
    with pytest.raises(EvaluationError, match="duplicate JSON object key"):
        evaluate_jsonl(nested, required_domains={"mathematics"})
