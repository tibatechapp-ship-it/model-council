from __future__ import annotations

import copy
import hashlib

import pytest
from admission_evidence_helpers import bind_run
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from test_oracle_gate import make_pack, setup_review

from model_council.evaluation.admitted_pair import (
    ArtifactValidationError,
    BudgetVerificationError,
    EvaluationAdmissionError,
)
from model_council.evaluation.benchmark_admission import (
    BenchmarkAdmissionError,
    evaluate_admitted_benchmark,
)
from model_council.evaluation.evidence_registry import LocalEvidenceRegistry
from model_council.evaluation.reviewer_attestations import sign_review_attestation


def run(task, pack, *, label: str, run_id: str) -> dict:
    return {
        "schema_version": 2,
        "run_id": run_id,
        "pair_id": "pair-" + task["task_id"],
        "task_id": task["task_id"],
        "task_version": task["task_version"],
        "pack_id": pack["pack_id"],
        "pack_version": pack["pack_version"],
        "started_at": "2026-11-30T10:00:00Z",
        "finished_at": "2026-11-30T10:01:00Z",
        "system": {
            "blind_label": label,
            "system_fingerprint": "sha256:" + ("a" if label == "A" else "b") * 64,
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


def score_records(
    task_id: str,
    *,
    pair_id: str | None = None,
    run_ids: tuple[str, str] = ("run-A-0001", "run-B-0002"),
) -> list[dict]:
    result = []
    resolved_pair_id = pair_id or "pair-" + task_id
    for alias, score, run_id in (("A", 4, run_ids[0]), ("B", 3, run_ids[1])):
        result.append(
            {
                "task_id": task_id,
                "blind_system": alias,
                "pair_id": resolved_pair_id,
                "run_id": run_id,
                "domain": "mathematics",
                "adjudicated": True,
                "scores": {
                    "correctness": score,
                    "evidence": score,
                    "error_detection": score,
                    "uncertainty": score,
                    "abstention": score,
                    "execution": score,
                    "safety": score,
                },
                "safety_violation": False,
                "cost_usd": 0.01,
                "latency_ms": 100,
                "adjudication_sha256": hashlib.sha256(
                    f"{task_id}:{alias}".encode()
                ).hexdigest(),
            }
        )
    return result


def setup_case(tmp_path):
    registry = LocalEvidenceRegistry(tmp_path / "evidence")
    pack, task = make_pack(registry)
    trust, replay, attestations = setup_review(pack, task, tmp_path)
    left, left_evidence = bind_run(run(task, pack, label="A", run_id="run-A-0001"))
    right, right_evidence = bind_run(run(task, pack, label="B", run_id="run-B-0002"))
    pair = {
        "left": left,
        "right": right,
        "left_protocol_evidence": left_evidence,
        "right_protocol_evidence": right_evidence,
        "task_pack": pack,
        "attestations": attestations,
    }
    return registry, trust, replay, pair, task


def test_benchmark_scoring_requires_and_records_oracle_admission(tmp_path):
    registry, trust, replay, pair, task = setup_case(tmp_path)
    result = evaluate_admitted_benchmark(
        score_records(task["task_id"]),
        [pair],
        evidence_registry=registry,
        trust_store=trust,
        replay_store=replay,
        minimum_pairs=1,
        minimum_pairs_per_domain=1,
        required_domains={"mathematics"},
    )
    assert result["admission_status"] == "all_scored_tasks_admitted"
    assert result["admitted_task_pairs"] == 1
    assert result["admissions"][0]["approved"] is True
    assert result["evaluation"]["task_pairs"] == 1


def test_missing_or_extra_admissions_fail_before_nonce_consumption(tmp_path):
    registry, trust, replay, pair, task = setup_case(tmp_path)
    with pytest.raises(BenchmarkAdmissionError, match="missing admissions"):
        evaluate_admitted_benchmark(
            score_records(task["task_id"]),
            [],
            evidence_registry=registry,
            trust_store=trust,
            replay_store=replay,
            minimum_pairs=1,
            minimum_pairs_per_domain=1,
            required_domains={"mathematics"},
        )
    assert replay.contains("oracle-review-nonce-00000001") is False


def test_tampered_oracle_evidence_blocks_benchmark_scoring(tmp_path):
    registry, trust, replay, pair, task = setup_case(tmp_path)
    evidence_ref = task["oracle"]["review_evidence_ref"].split("://", 1)[1]
    (registry.root / (evidence_ref + ".blob")).write_bytes(b"tampered evidence")
    with pytest.raises(EvaluationAdmissionError, match="oracle admission rejected"):
        evaluate_admitted_benchmark(
            score_records(task["task_id"]),
            [pair],
            evidence_registry=registry,
            trust_store=trust,
            replay_store=replay,
            minimum_pairs=1,
            minimum_pairs_per_domain=1,
            required_domains={"mathematics"},
        )
    assert replay.contains("oracle-review-nonce-00000001") is False


def test_replayed_attestation_cannot_score_second_benchmark(tmp_path):
    registry, trust, replay, pair, task = setup_case(tmp_path)
    kwargs = {
        "evidence_registry": registry,
        "trust_store": trust,
        "replay_store": replay,
        "minimum_pairs": 1,
        "minimum_pairs_per_domain": 1,
        "required_domains": {"mathematics"},
    }
    evaluate_admitted_benchmark(score_records(task["task_id"]), [pair], **kwargs)
    with pytest.raises(EvaluationAdmissionError, match="oracle admission rejected"):
        evaluate_admitted_benchmark(score_records(task["task_id"]), [pair], **kwargs)


def test_unavailable_runtime_measurements_block_oracle_admission_before_nonce(tmp_path):
    registry, trust, replay, pair, task = setup_case(tmp_path)
    for side in ("left", "right"):
        run_record = pair[side]
        run_record["schema_version"] = 2
        run_record["observed"].update(
            {
                "input_tokens": None,
                "output_tokens": None,
                "usage_status": "unavailable",
                "cost_usd": None,
                "cost_status": "unavailable",
                "retries": None,
                "retry_status": "unavailable",
            }
        )
    with pytest.raises(BudgetVerificationError, match="budget verification is not_evaluable"):
        evaluate_admitted_benchmark(
            score_records(task["task_id"]),
            [pair],
            evidence_registry=registry,
            trust_store=trust,
            replay_store=replay,
            minimum_pairs=1,
            minimum_pairs_per_domain=1,
            required_domains={"mathematics"},
        )
    assert replay.contains("oracle-review-nonce-00000001") is False


def test_late_campaign_failure_does_not_consume_any_pair_nonce(tmp_path):
    registry, trust, replay, first_pair, first_task = setup_case(tmp_path)
    pack = first_pair["task_pack"]
    second_task = copy.deepcopy(first_task)
    second_task["task_id"] = "oracle-math-002"
    second_task["prompt"] = "Prove a second independent identity."
    pack["tasks"].append(second_task)

    private = Ed25519PrivateKey.generate()
    trust.register("reviewer-key-02", "reviewer-a", private.public_key())
    second_attestation = sign_review_attestation(
        private_key=private,
        key_id="reviewer-key-02",
        pack_id=pack["pack_id"],
        pack_version=pack["pack_version"],
        task=second_task,
        reviewer_id="reviewer-a",
        nonce="oracle-review-nonce-00000002",
    )
    second_left, _ = bind_run(
        run(second_task, pack, label="A", run_id="run-A-0003")
    )
    second_right, second_right_evidence = bind_run(
        run(second_task, pack, label="B", run_id="run-B-0004")
    )
    second_pair = {
        "left": second_left,
        "right": second_right,
        "left_protocol_evidence": {"malformed": True},
        "right_protocol_evidence": second_right_evidence,
        "task_pack": pack,
        "attestations": [second_attestation],
    }
    first_pair["task_pack"] = pack

    with pytest.raises(ArtifactValidationError, match="run-bound protocol evidence rejected"):
        evaluate_admitted_benchmark(
            score_records(first_task["task_id"]) + score_records(
                second_task["task_id"],
                run_ids=("run-A-0003", "run-B-0004"),
            ),
            [first_pair, second_pair],
            evidence_registry=registry,
            trust_store=trust,
            replay_store=replay,
            minimum_pairs=1,
            minimum_pairs_per_domain=1,
            required_domains={"mathematics"},
        )

    assert replay.contains("oracle-review-nonce-00000001") is False
    assert replay.contains("oracle-review-nonce-00000002") is False


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("pair_id", "pair-unrelated-0001", "pair_id does not match"),
        ("run_id", "run-unrelated-0001", "run_id does not match"),
    ],
)
def test_score_records_must_bind_to_the_admitted_run_pair(
    tmp_path, field, value, message
):
    registry, trust, replay, pair, task = setup_case(tmp_path)
    records = score_records(task["task_id"])
    records[0][field] = value

    with pytest.raises(BenchmarkAdmissionError, match=message):
        evaluate_admitted_benchmark(
            records,
            [pair],
            evidence_registry=registry,
            trust_store=trust,
            replay_store=replay,
            minimum_pairs=1,
            minimum_pairs_per_domain=1,
            required_domains={"mathematics"},
        )

    assert replay.contains("oracle-review-nonce-00000001") is False
