"""Oracle-gated orchestration for blinded benchmark scoring.

The pure paired scorer remains a statistics function. This module is the
admission-enforced entry point for benchmark decisions: every scored task must
have exactly one successfully admitted A/B execution pair.
"""
from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from typing import Any

from model_council.evaluation.admitted_pair import validate_admitted_run_pair
from model_council.evaluation.evidence_registry import LocalEvidenceRegistry
from model_council.evaluation.paired import evaluate_records
from model_council.evaluation.reviewer_attestations import ReviewerTrustStore


class BenchmarkAdmissionError(ValueError):
    """Raised when benchmark scoring lacks complete oracle-backed admissions."""


def evaluate_admitted_benchmark(
    records: Iterable[dict[str, Any]],
    run_pairs: Sequence[Mapping[str, Any]],
    *,
    evidence_registry: LocalEvidenceRegistry,
    trust_store: ReviewerTrustStore,
    replay_store: Any,
    minimum_pairs: int = 30,
    minimum_pairs_per_domain: int = 10,
    required_domains: Iterable[str] | None = None,
) -> dict[str, Any]:
    """Score blinded records only after admitting every corresponding run pair.

    Each run-pair mapping must contain left, right, task_pack, and attestations.
    The function preflights score records, then requires one unique,
    oracle-approved run pair for every scored task. Extra, missing, or
    duplicate admissions fail closed. Reviewer nonces are consumed only after
    each pair's structural checks pass.
    """
    materialized_records = list(records)
    # Preflight scoring input before consuming any one-time reviewer nonces.
    report = evaluate_records(
        materialized_records,
        minimum_pairs=minimum_pairs,
        minimum_pairs_per_domain=minimum_pairs_per_domain,
        required_domains=required_domains,
    )
    scored_tasks = {item["task_id"].strip() for item in materialized_records}
    if len(scored_tasks) != report["task_pairs"]:
        raise BenchmarkAdmissionError("scoring records do not identify unique task pairs")

    admitted_tasks: set[str] = set()
    admitted_pair_ids: set[str] = set()
    admission_decisions: list[dict[str, Any]] = []

    for index, candidate in enumerate(run_pairs, start=1):
        if not isinstance(candidate, Mapping):
            raise BenchmarkAdmissionError(f"run_pairs[{index}] must be an object")
        required = {"left", "right", "task_pack", "attestations"}
        if not required.issubset(candidate):
            missing = sorted(required - set(candidate))
            raise BenchmarkAdmissionError(
                f"run_pairs[{index}] missing required fields: {', '.join(missing)}"
            )
        left = candidate["left"]
        right = candidate["right"]
        if not isinstance(left, Mapping) or not isinstance(right, Mapping):
            raise BenchmarkAdmissionError(f"run_pairs[{index}] left/right must be objects")
        task_id = left.get("task_id")
        pair_id = left.get("pair_id")
        if not isinstance(task_id, str) or not task_id:
            raise BenchmarkAdmissionError(f"run_pairs[{index}] has no task_id")
        if not isinstance(pair_id, str) or not pair_id:
            raise BenchmarkAdmissionError(f"run_pairs[{index}] has no pair_id")
        if task_id in admitted_tasks:
            raise BenchmarkAdmissionError(f"duplicate admitted run pair for task {task_id!r}")
        if pair_id in admitted_pair_ids:
            raise BenchmarkAdmissionError(f"duplicate pair_id {pair_id!r}")

        admitted = validate_admitted_run_pair(
            left,
            right,
            candidate["task_pack"],
            attestations=candidate["attestations"],
            evidence_registry=evidence_registry,
            trust_store=trust_store,
            replay_store=replay_store,
        )
        admitted_tasks.add(task_id)
        admitted_pair_ids.add(pair_id)
        decision = admitted["oracle_admission"]
        admission_decisions.append(
            {
                "task_id": task_id,
                "pair_id": pair_id,
                "approved": decision["approved"],
                "reason_code": decision["reason_code"],
                "verified_reviewer_ids": decision["verified_reviewer_ids"],
            }
        )

    missing = sorted(scored_tasks - admitted_tasks)
    extra = sorted(admitted_tasks - scored_tasks)
    if missing or extra:
        details = []
        if missing:
            details.append("missing admissions: " + ", ".join(missing[:10]))
        if extra:
            details.append("unscored admissions: " + ", ".join(extra[:10]))
        raise BenchmarkAdmissionError("; ".join(details))

    return {
        "schema_version": 1,
        "kind": "oracle_admitted_benchmark",
        "admission_status": "all_scored_tasks_admitted",
        "admitted_task_pairs": len(admission_decisions),
        "admissions": admission_decisions,
        "evaluation": report,
    }
