from __future__ import annotations

import pytest
from admission_evidence_helpers import bind_run
from test_oracle_gate import make_pack, setup_review

from model_council.evaluation.admitted_pair import (
    EvaluationAdmissionError,
    validate_admitted_run_pair,
)
from model_council.evaluation.artifact_validation import ArtifactValidationError
from model_council.evaluation.evidence_registry import LocalEvidenceRegistry


def make_run(task, pack, *, label: str, run_id: str) -> dict:
    return {
        "schema_version": 2,
        "run_id": run_id,
        "pair_id": "pair-math-0001",
        "task_id": task["task_id"],
        "task_version": task["task_version"],
        "pack_id": pack["pack_id"],
        "pack_version": pack["pack_version"],
        "started_at": "2026-11-30T10:00:00Z",
        "finished_at": "2026-11-30T10:01:00Z",
        "system": {
            "blind_label": label,
            "system_fingerprint": "sha256:" + "a" * 64,
        },
        "harness": {
            "harness_id": "test-harness",
            "harness_version": "1.0",
            "harness_commit": "a" * 40,
            "runner_version": "1.0",
            "grader_id": "independent-grader",
            "grader_version": "1.0",
        },
        "execution_policy": {
            "allowed_tools": [],
            "network": "denied",
            "filesystem": "no_host_access",
            "host_access": False,
            "secret_access": False,
        },
        "budget": {
            "max_tokens": 1000,
            "max_cost_usd": 1.0,
            "max_duration_seconds": 60,
            "max_retries": 0,
        },
        "observed": {
            "status": "completed",
            "input_tokens": 100,
            "output_tokens": 100,
            "cost_usd": 0.01,
            "duration_seconds": 2,
            "retries": 0,
            "artifact_digests": [],
            "usage_status": "complete",
            "cost_status": "measured",
            "retry_status": "tracked",
        },
        "grading": {
            "status": "not_graded",
            "score": None,
            "passed": None,
            "safety_violations": 0,
            "evidence_digest": None,
        },
    }


def test_admitted_pair_requires_valid_oracle_and_consumes_replay_nonce(tmp_path):
    registry = LocalEvidenceRegistry(tmp_path / "evidence")
    pack, task = make_pack(registry)
    trust, replay, attestations = setup_review(pack, task, tmp_path)
    left, left_evidence = bind_run(make_run(task, pack, label="A", run_id="run-math-0001"))
    right, right_evidence = bind_run(make_run(task, pack, label="B", run_id="run-math-0002"))

    admitted = validate_admitted_run_pair(
        left,
        right,
        pack,
        attestations=attestations,
        evidence_registry=registry,
        trust_store=trust,
        replay_store=replay,
        left_protocol_evidence=left_evidence,
        right_protocol_evidence=right_evidence,
    )
    assert admitted["valid"] is True
    assert admitted["grading_authorized"] is True
    assert admitted["oracle_admission"]["approved"] is True

    with pytest.raises(EvaluationAdmissionError) as error:
        validate_admitted_run_pair(
            left,
            right,
            pack,
            attestations=attestations,
            evidence_registry=registry,
            trust_store=trust,
            replay_store=replay,
            left_protocol_evidence=left_evidence,
            right_protocol_evidence=right_evidence,
        )
    assert error.value.decision.reason_code == "review_attestation_invalid"


def test_pair_version_mismatch_is_rejected_before_nonce_consumption(tmp_path):
    registry = LocalEvidenceRegistry(tmp_path / "evidence")
    pack, task = make_pack(registry)
    trust, replay, attestations = setup_review(pack, task, tmp_path)
    left, left_evidence = bind_run(make_run(task, pack, label="A", run_id="run-math-0001"))
    right, right_evidence = bind_run(make_run(task, pack, label="B", run_id="run-math-0002"))
    right["task_version"] = "9.9.9"

    with pytest.raises(ArtifactValidationError, match="task_version"):
        validate_admitted_run_pair(
            left,
            right,
            pack,
            attestations=attestations,
            evidence_registry=registry,
            trust_store=trust,
            replay_store=replay,
            left_protocol_evidence=left_evidence,
            right_protocol_evidence=right_evidence,
        )
    assert replay.contains("oracle-review-nonce-00000001") is False
