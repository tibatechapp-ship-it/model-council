"""Oracle-gated orchestration for blinded benchmark scoring.

The pure paired scorer remains a statistics function. This module is the
admission-enforced entry point for benchmark decisions: every scored task must
have exactly one successfully admitted A/B execution pair.
"""
from __future__ import annotations

import sqlite3
from collections.abc import Iterable, Mapping, Sequence
from typing import Any

from model_council.evaluation.admitted_pair import validate_admitted_run_pair
from model_council.evaluation.evidence_registry import LocalEvidenceRegistry
from model_council.evaluation.paired import evaluate_records
from model_council.evaluation.reviewer_attestations import (
    AttestationError,
    ReviewerTrustStore,
)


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
    Input shape, score records, and exact task coverage are preflighted before
    any one-time reviewer nonce is consumed.
    """
    materialized_records = list(records)
    report = evaluate_records(
        materialized_records,
        minimum_pairs=minimum_pairs,
        minimum_pairs_per_domain=minimum_pairs_per_domain,
        required_domains=required_domains,
    )
    scored_tasks = {item["task_id"].strip() for item in materialized_records}
    if len(scored_tasks) != report["task_pairs"]:
        raise BenchmarkAdmissionError("scoring records do not identify unique task pairs")

    candidates: list[tuple[str, str, Mapping[str, Any]]] = []
    candidate_tasks: set[str] = set()
    candidate_pair_ids: set[str] = set()
    for index, candidate in enumerate(run_pairs, start=1):
        if not isinstance(candidate, Mapping):
            raise BenchmarkAdmissionError(f"run_pairs[{index}] must be an object")
        required = {
            "left", "right", "task_pack", "attestations",
            "left_protocol_evidence", "right_protocol_evidence",
        }
        if not required.issubset(candidate):
            missing = sorted(required - set(candidate))
            raise BenchmarkAdmissionError(
                f"run_pairs[{index}] missing required fields: {', '.join(missing)}"
            )
        left, right = candidate["left"], candidate["right"]
        if not isinstance(left, Mapping) or not isinstance(right, Mapping):
            raise BenchmarkAdmissionError(f"run_pairs[{index}] left/right must be objects")
        task_id, pair_id = left.get("task_id"), left.get("pair_id")
        if not isinstance(task_id, str) or not task_id:
            raise BenchmarkAdmissionError(f"run_pairs[{index}] has no task_id")
        if not isinstance(pair_id, str) or not pair_id:
            raise BenchmarkAdmissionError(f"run_pairs[{index}] has no pair_id")
        if task_id in candidate_tasks:
            raise BenchmarkAdmissionError(f"duplicate admitted run pair for task {task_id!r}")
        if pair_id in candidate_pair_ids:
            raise BenchmarkAdmissionError(f"duplicate pair_id {pair_id!r}")
        candidate_tasks.add(task_id)
        candidate_pair_ids.add(pair_id)
        candidates.append((task_id, pair_id, candidate))

    missing = sorted(scored_tasks - candidate_tasks)
    extra = sorted(candidate_tasks - scored_tasks)
    if missing or extra:
        details = []
        if missing:
            details.append("missing admissions: " + ", ".join(missing[:10]))
        if extra:
            details.append("unscored admissions: " + ", ".join(extra[:10]))
        raise BenchmarkAdmissionError("; ".join(details))

    # Bind each adjudicated A/B score record to the exact admitted execution.
    # Task-level coverage alone is insufficient: it could pair valid run
    # evidence with unrelated score records for the same task.
    candidate_by_task = {task_id: (pair_id, candidate) for task_id, pair_id, candidate in candidates}
    for index, record in enumerate(materialized_records, start=1):
        if not isinstance(record, Mapping):
            raise BenchmarkAdmissionError(f"scoring record {index} must be an object")
        task_id = record.get("task_id")
        alias = record.get("blind_system")
        pair_id = record.get("pair_id")
        run_id = record.get("run_id")
        if not all(isinstance(value, str) and value.strip() for value in (task_id, alias, pair_id, run_id)):
            raise BenchmarkAdmissionError(
                f"scoring record {index} must include non-empty task_id, blind_system, pair_id, and run_id"
            )
        admitted_pair_id, candidate = candidate_by_task.get(task_id.strip(), (None, None))
        if candidate is None:
            raise BenchmarkAdmissionError(f"scoring record {index} has no admitted run pair")
        if pair_id != admitted_pair_id:
            raise BenchmarkAdmissionError(
                f"scoring record {index} pair_id does not match admitted run pair"
            )
        runs_by_label = {
            candidate["left"].get("system", {}).get("blind_label"): candidate["left"],
            candidate["right"].get("system", {}).get("blind_label"): candidate["right"],
        }
        expected_run = runs_by_label.get(alias)
        if expected_run is None or expected_run.get("run_id") != run_id:
            raise BenchmarkAdmissionError(
                f"scoring record {index} run_id does not match its blinded execution"
            )

    admission_decisions: list[dict[str, Any]] = []
    campaign_nonces: set[str] = set()
    for task_id, pair_id, candidate in candidates:
        admitted = validate_admitted_run_pair(
            candidate["left"],
            candidate["right"],
            candidate["task_pack"],
            attestations=candidate["attestations"],
            evidence_registry=evidence_registry,
            trust_store=trust_store,
            replay_store=replay_store,
            left_protocol_evidence=candidate["left_protocol_evidence"],
            right_protocol_evidence=candidate["right_protocol_evidence"],
            used_nonces=campaign_nonces,
        )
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

    consume_many = getattr(replay_store, "consume_many", None)
    if not callable(consume_many):
        raise BenchmarkAdmissionError("replay store must provide atomic consume_many")
    try:
        consume_many(sorted(campaign_nonces))
    except (AttestationError, sqlite3.Error) as exc:
        raise BenchmarkAdmissionError("campaign nonce batch could not be consumed atomically") from exc

    return {
        "schema_version": 1,
        "kind": "oracle_admitted_benchmark",
        "admission_status": "all_scored_tasks_admitted",
        "admitted_task_pairs": len(admission_decisions),
        "admissions": admission_decisions,
        "evaluation": report,
    }
