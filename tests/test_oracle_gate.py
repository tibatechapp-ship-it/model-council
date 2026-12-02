from __future__ import annotations

import copy

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from model_council.evaluation.evidence_registry import LocalEvidenceRegistry
from model_council.evaluation.oracle_gate import evaluate_oracle_gate
from model_council.evaluation.reviewer_attestations import (
    SQLiteReplayStore,
    SQLiteReviewerTrustStore,
    sign_review_attestation,
)


def make_pack(evidence_registry, *, review_status="human_verified", reviewers=("reviewer-a",)):
    evidence = b"independent oracle review: reproduced exact expected result"
    reference, digest = evidence_registry.put(evidence)
    task = {
        "task_id": "oracle-math-001",
        "author_id": "task-author",
        "domain": "mathematics",
        "task_version": "1.0.0",
        "prompt": "Prove the stated identity.",
        "expected_artifact": {"statement": "identity"},
        "oracle": {
            "kind": "formal_proof_checker",
            "review_status": review_status,
            "description": "Independent proof checker reproduction",
            "reviewer_ids": list(reviewers),
            "reviewed_at": "2026-11-30T10:00:00Z",
            "review_method": "formal_checker",
            "review_evidence_digest": digest,
            "review_evidence_ref": reference,
        },
        "grading_method": {"type": "proof_checker"},
        "difficulty": "advanced",
        "source_provenance": {"kind": "original", "description": "Original benchmark task"},
        "created_at": "2026-11-29T10:00:00Z",
        "sealed_at": None,
        "split": "public_dev",
        "leakage_policy": {
            "classification": "public",
            "allowed_roles": ["evaluator"],
            "must_not_enter_public_repo": False,
            "access_log_required": False,
            "rotation_on_leak": False,
        },
    }
    return {
        "pack_id": "sealed-math",
        "pack_version": "1.0.0",
        "created_at": "2026-11-29T10:00:00Z",
        "split": "public_dev",
        "tasks": [task],
    }, task


def setup_review(pack, task, tmp_path):
    trust = SQLiteReviewerTrustStore(tmp_path / "trust.sqlite3")
    replay = SQLiteReplayStore(tmp_path / "replay.sqlite3")
    attestations = []
    for index, reviewer_id in enumerate(task["oracle"]["reviewer_ids"], start=1):
        private = Ed25519PrivateKey.generate()
        key_id = f"reviewer-key-{index:02d}"
        trust.register(key_id, reviewer_id, private.public_key())
        attestations.append(
            sign_review_attestation(
                private_key=private,
                key_id=key_id,
                pack_id=pack["pack_id"],
                pack_version=pack["pack_version"],
                task=task,
                reviewer_id=reviewer_id,
                nonce=f"oracle-review-nonce-{index:08d}",
            )
        )
    return trust, replay, attestations


def test_oracle_gate_approves_only_verified_evidence_and_reviewers(tmp_path):
    registry = LocalEvidenceRegistry(tmp_path / "evidence")
    pack, task = make_pack(registry)
    trust, replay, attestations = setup_review(pack, task, tmp_path)

    decision = evaluate_oracle_gate(
        pack,
        task_id=task["task_id"],
        attestations=attestations,
        evidence_registry=registry,
        trust_store=trust,
        replay_store=replay,
    )

    assert decision.approved is True
    assert decision.status == "approved_for_evaluation"
    assert decision.reason_code == "evidence_and_review_verified"
    assert decision.verified_reviewer_ids == ("reviewer-a",)
    assert decision.evidence_digest == task["oracle"]["review_evidence_digest"]
    assert decision.to_dict()["verified_reviewer_ids"] == ["reviewer-a"]


def test_oracle_gate_requires_two_signatures_for_dual_verified(tmp_path):
    registry = LocalEvidenceRegistry(tmp_path / "evidence")
    pack, task = make_pack(
        registry,
        review_status="dual_verified",
        reviewers=("reviewer-a", "reviewer-b"),
    )
    trust, replay, attestations = setup_review(pack, task, tmp_path)

    denied = evaluate_oracle_gate(
        pack,
        task_id=task["task_id"],
        attestations=attestations[:1],
        evidence_registry=registry,
        trust_store=trust,
        replay_store=replay,
    )
    assert denied.approved is False
    assert denied.reason_code == "review_attestation_invalid"

    approved = evaluate_oracle_gate(
        pack,
        task_id=task["task_id"],
        attestations=attestations,
        evidence_registry=registry,
        trust_store=trust,
        replay_store=replay,
    )
    assert approved.approved is True
    assert set(approved.verified_reviewer_ids) == {"reviewer-a", "reviewer-b"}


def test_oracle_gate_rejects_evidence_digest_mismatch_before_consuming_nonce(tmp_path):
    registry = LocalEvidenceRegistry(tmp_path / "evidence")
    pack, task = make_pack(registry)
    trust, replay, attestations = setup_review(pack, task, tmp_path)
    artifact = registry.root / (task["oracle"]["review_evidence_ref"].split("://", 1)[1] + ".blob")
    artifact.write_bytes(b"tampered after review")

    denied = evaluate_oracle_gate(
        pack,
        task_id=task["task_id"],
        attestations=attestations,
        evidence_registry=registry,
        trust_store=trust,
        replay_store=replay,
    )
    assert denied.approved is False
    assert denied.reason_code == "evidence_digest_mismatch"
    assert replay.contains("oracle-review-nonce-00000001") is False


def test_oracle_gate_rejects_missing_evidence_and_unknown_tasks(tmp_path):
    registry = LocalEvidenceRegistry(tmp_path / "evidence")
    pack, task = make_pack(registry)
    trust, replay, attestations = setup_review(pack, task, tmp_path)
    task["oracle"]["review_evidence_ref"] = "review-artifact://" + "A" * 43

    missing = evaluate_oracle_gate(
        pack,
        task_id=task["task_id"],
        attestations=attestations,
        evidence_registry=registry,
        trust_store=trust,
        replay_store=replay,
    )
    assert missing.reason_code == "evidence_not_found"

    unknown = evaluate_oracle_gate(
        pack,
        task_id="does-not-exist",
        attestations=attestations,
        evidence_registry=registry,
        trust_store=trust,
        replay_store=replay,
    )
    assert unknown.reason_code == "task_not_found_or_ambiguous"



def test_oracle_gate_persists_replay_nonces_with_memory_mirror(tmp_path):
    registry = LocalEvidenceRegistry(tmp_path / "evidence")
    pack, task = make_pack(registry)
    trust, replay, attestations = setup_review(pack, task, tmp_path)
    used = set()

    first = evaluate_oracle_gate(
        pack,
        task_id=task["task_id"],
        attestations=attestations,
        evidence_registry=registry,
        trust_store=trust,
        replay_store=replay,
        used_nonces=used,
    )
    nonce = attestations[0]["payload"]["nonce"]
    assert first.approved is True
    assert nonce in used
    # Campaign collectors defer durable consumption until the full batch passes.
    assert replay.contains(nonce) is False
    replay.consume_many(sorted(used))

    # A fresh process-local set cannot bypass the durable replay store.
    second = evaluate_oracle_gate(
        pack,
        task_id=task["task_id"],
        attestations=attestations,
        evidence_registry=registry,
        trust_store=trust,
        replay_store=replay,
        used_nonces=set(),
    )
    assert second.approved is False
    assert second.reason_code == "review_attestation_invalid"


def test_oracle_gate_rejects_replay_and_invalid_pack(tmp_path):
    registry = LocalEvidenceRegistry(tmp_path / "evidence")
    pack, task = make_pack(registry)
    trust, replay, attestations = setup_review(pack, task, tmp_path)
    first = evaluate_oracle_gate(
        pack, task_id=task["task_id"], attestations=attestations,
        evidence_registry=registry, trust_store=trust, replay_store=replay,
    )
    second = evaluate_oracle_gate(
        pack, task_id=task["task_id"], attestations=attestations,
        evidence_registry=registry, trust_store=trust, replay_store=replay,
    )
    assert first.approved is True
    assert second.approved is False
    assert second.reason_code == "review_attestation_invalid"

    invalid_pack = copy.deepcopy(pack)
    invalid_pack["tasks"][0]["author_id"] = "reviewer-a"
    invalid = evaluate_oracle_gate(
        invalid_pack, task_id=task["task_id"], attestations=[],
        evidence_registry=registry, trust_store=trust, replay_store=replay,
    )
    assert invalid.approved is False
    assert invalid.reason_code == "invalid_task_pack"
