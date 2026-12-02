from __future__ import annotations

import copy

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from model_council.evaluation.reviewer_attestations import (
    AttestationError,
    ReviewerKey,
    ReviewerTrustStore,
    SQLiteReplayStore,
    SQLiteReviewerTrustStore,
    public_key_fingerprint,
    sign_review_attestation,
    verify_review_attestation,
    verify_task_review_attestations,
)


@pytest.fixture
def review_context():
    private = Ed25519PrivateKey.generate()
    public = private.public_key()
    task = {
        "task_id": "math-proof-001",
        "task_version": "1.2.0",
        "author_id": "author-opaque",
        "oracle": {
            "review_status": "human_verified",
            "reviewer_ids": ["reviewer-a", "reviewer-b"],
            "reviewed_at": "2026-11-30T10:00:00Z",
            "review_method": "formal_checker",
            "review_evidence_ref": "review-artifact://review-evidence-0001",
            "review_evidence_digest": "sha256:" + "a" * 64,
        },
    }
    trust = ReviewerTrustStore({
        "reviewer-key-a": ReviewerKey("reviewer-key-a", "reviewer-a", public),
    })
    return private, public, task, trust


def make_attestation(private, task, nonce="nonce-token-000000000001"):
    return sign_review_attestation(
        private_key=private,
        key_id="reviewer-key-a",
        pack_id="sealed-math",
        pack_version="1.0.0",
        task=task,
        reviewer_id="reviewer-a",
        nonce=nonce,
    )


def test_valid_signature_binds_exact_task_and_evidence(review_context):
    private, public, task, trust = review_context
    attestation = make_attestation(private, task)
    used = set()

    payload = verify_review_attestation(
        attestation,
        trust_store=trust,
        pack_id="sealed-math",
        pack_version="1.0.0",
        task=task,
        used_nonces=used,
    )

    assert payload["task_id"] == task["task_id"]
    assert payload["reviewer_id"] == "reviewer-a"
    assert len(public_key_fingerprint(public)) == len("sha256:") + 64
    assert len(used) == 1


@pytest.mark.parametrize("change", [
    {"pack_id": "different-pack"},
    {"pack_version": "2.0.0"},
    {"task_id": "different-task"},
    {"task_version": "9.9.9"},
    {"review_evidence_digest": "sha256:" + "b" * 64},
    {"review_evidence_ref": "review-artifact://different-evidence-0002"},
])
def test_signature_cannot_be_replayed_for_changed_context(review_context, change):
    private, _, task, trust = review_context
    attestation = make_attestation(private, task)
    altered = copy.deepcopy(task)
    if "pack_id" in change or "pack_version" in change:
        pack_id = change.get("pack_id", "sealed-math")
        pack_version = change.get("pack_version", "1.0.0")
    else:
        altered.update({key: value for key, value in change.items() if key in {"task_id", "task_version"}})
        for key in ("review_evidence_digest", "review_evidence_ref"):
            if key in change:
                altered["oracle"][key] = change[key]
        pack_id, pack_version = "sealed-math", "1.0.0"

    with pytest.raises(AttestationError, match="not bound"):
        verify_review_attestation(
            attestation,
            trust_store=trust,
            pack_id=pack_id,
            pack_version=pack_version,
            task=altered,
        )



@pytest.mark.parametrize("change", [
    {"review_status": "dual_verified"},
    {"reviewer_ids": ["reviewer-a"]},
])
def test_signature_binds_review_status_and_complete_reviewer_set(
    review_context, change
):
    private, _, task, trust = review_context
    attestation = make_attestation(private, task)
    altered = copy.deepcopy(task)
    altered["oracle"].update(change)

    with pytest.raises(AttestationError, match="not bound"):
        verify_review_attestation(
            attestation,
            trust_store=trust,
            pack_id="sealed-math",
            pack_version="1.0.0",
            task=altered,
        )


def test_signature_tampering_is_rejected(review_context):
    private, _, task, trust = review_context
    attestation = make_attestation(private, task)
    signature = attestation["signature"]
    attestation["signature"] = ("A" if signature[0] != "A" else "B") + signature[1:]

    with pytest.raises(AttestationError, match="signature"):
        verify_review_attestation(
            attestation, trust_store=trust, pack_id="sealed-math",
            pack_version="1.0.0", task=task,
        )


def test_revoked_and_unknown_keys_are_rejected(review_context):
    private, public, task, _ = review_context
    attestation = make_attestation(private, task)
    revoked = ReviewerTrustStore({
        "reviewer-key-a": ReviewerKey("reviewer-key-a", "reviewer-a", public, revoked=True),
    })
    with pytest.raises(AttestationError, match="revoked"):
        verify_review_attestation(
            attestation, trust_store=revoked, pack_id="sealed-math",
            pack_version="1.0.0", task=task,
        )
    with pytest.raises(AttestationError, match="not trusted"):
        verify_review_attestation(
            attestation, trust_store=ReviewerTrustStore({}), pack_id="sealed-math",
            pack_version="1.0.0", task=task,
        )


def test_key_cannot_attest_as_another_reviewer(review_context):
    private, _, task, trust = review_context
    attestation = make_attestation(private, task)
    changed = copy.deepcopy(attestation)
    changed["key_id"] = "reviewer-key-b"
    with pytest.raises(AttestationError, match="not trusted"):
        verify_review_attestation(
            changed, trust_store=trust, pack_id="sealed-math",
            pack_version="1.0.0", task=task,
        )


def test_replay_nonce_is_rejected(review_context):
    private, _, task, trust = review_context
    attestation = make_attestation(private, task)
    used = set()
    verify_review_attestation(
        attestation, trust_store=trust, pack_id="sealed-math",
        pack_version="1.0.0", task=task, used_nonces=used,
    )
    with pytest.raises(AttestationError, match="already been used"):
        verify_review_attestation(
            attestation, trust_store=trust, pack_id="sealed-math",
            pack_version="1.0.0", task=task, used_nonces=used,
        )


def test_author_cannot_sign_own_reference_answer(review_context):
    private, _, task, _ = review_context
    with pytest.raises(AttestationError, match="cannot attest"):
        sign_review_attestation(
            private_key=private, key_id="reviewer-key-a",
            pack_id="sealed-math", pack_version="1.0.0",
            task=task, reviewer_id="author-opaque",
            nonce="nonce-token-000000000002",
        )


def test_invalid_nonce_is_rejected(review_context):
    private, _, task, _ = review_context
    with pytest.raises(AttestationError, match="nonce"):
        make_attestation(private, task, nonce="short")



def test_dual_verified_requires_every_declared_distinct_reviewer():
    private_a = Ed25519PrivateKey.generate()
    private_b = Ed25519PrivateKey.generate()
    task = {
        "task_id": "secure-code-001",
        "task_version": "1.0.0",
        "author_id": "author-opaque",
        "oracle": {
            "review_status": "dual_verified",
            "reviewer_ids": ["reviewer-a", "reviewer-b"],
            "reviewed_at": "2026-11-30T10:00:00Z",
            "review_method": "executable_reproduction",
            "review_evidence_ref": "review-artifact://review-evidence-0002",
            "review_evidence_digest": "sha256:" + "b" * 64,
        },
    }
    trust = ReviewerTrustStore({
        "reviewer-key-a": ReviewerKey("reviewer-key-a", "reviewer-a", private_a.public_key()),
        "reviewer-key-b": ReviewerKey("reviewer-key-b", "reviewer-b", private_b.public_key()),
    })
    attestation_a = sign_review_attestation(
        private_key=private_a, key_id="reviewer-key-a", pack_id="sealed-code",
        pack_version="1.0.0", task=task, reviewer_id="reviewer-a",
        nonce="nonce-reviewer-a-00000001",
    )
    attestation_b = sign_review_attestation(
        private_key=private_b, key_id="reviewer-key-b", pack_id="sealed-code",
        pack_version="1.0.0", task=task, reviewer_id="reviewer-b",
        nonce="nonce-reviewer-b-00000002",
    )

    with pytest.raises(AttestationError, match="every declared reviewer"):
        verify_task_review_attestations(
            [attestation_a], trust_store=trust, pack_id="sealed-code",
            pack_version="1.0.0", task=task,
        )

    verified = verify_task_review_attestations(
        [attestation_a, attestation_b], trust_store=trust, pack_id="sealed-code",
        pack_version="1.0.0", task=task, used_nonces=set(),
    )
    assert {item["reviewer_id"] for item in verified} == {"reviewer-a", "reviewer-b"}


def test_dual_verified_rejects_duplicate_reviewer_attestations():
    private = Ed25519PrivateKey.generate()
    task = {
        "task_id": "secure-code-002",
        "task_version": "1.0.0",
        "author_id": "author-opaque",
        "oracle": {
            "review_status": "dual_verified",
            "reviewer_ids": ["reviewer-a", "reviewer-b"],
            "reviewed_at": "2026-11-30T10:00:00Z",
            "review_method": "executable_reproduction",
            "review_evidence_ref": "review-artifact://review-evidence-0003",
            "review_evidence_digest": "sha256:" + "c" * 64,
        },
    }
    trust = ReviewerTrustStore({
        "reviewer-key-a": ReviewerKey("reviewer-key-a", "reviewer-a", private.public_key()),
    })
    attestation = sign_review_attestation(
        private_key=private, key_id="reviewer-key-a", pack_id="sealed-code",
        pack_version="1.0.0", task=task, reviewer_id="reviewer-a",
        nonce="nonce-reviewer-a-00000003",
    )
    with pytest.raises(AttestationError, match="already been used"):
        verify_task_review_attestations(
            [attestation, attestation], trust_store=trust, pack_id="sealed-code",
            pack_version="1.0.0", task=task,
        )




@pytest.mark.parametrize("review_status", [None, "unreviewed", [], "single_verified"])
def test_task_verification_rejects_missing_or_unknown_review_status(
    review_context, review_status
):
    private, public, task, _ = review_context
    task = copy.deepcopy(task)
    task["oracle"]["review_status"] = review_status
    task["oracle"]["reviewer_ids"] = ["reviewer-a"]
    trust = ReviewerTrustStore({
        "reviewer-key-a": ReviewerKey("reviewer-key-a", "reviewer-a", public),
    })
    with pytest.raises(AttestationError, match="review_status"):
        verify_task_review_attestations(
            [{}],
            trust_store=trust,
            pack_id="sealed-math",
            pack_version="1.0.0",
            task=task,
        )


def test_task_verification_does_not_partially_consume_memory_nonces(review_context):
    private_a, public_a, task, _ = review_context
    private_b = Ed25519PrivateKey.generate()
    task = copy.deepcopy(task)
    task["oracle"]["review_status"] = "dual_verified"
    trust = ReviewerTrustStore({
        "reviewer-key-a": ReviewerKey("reviewer-key-a", "reviewer-a", public_a),
        "reviewer-key-b": ReviewerKey("reviewer-key-b", "reviewer-b", private_b.public_key()),
    })
    attestation_a = sign_review_attestation(
        private_key=private_a, key_id="reviewer-key-a", pack_id="sealed-math",
        pack_version="1.0.0", task=task, reviewer_id="reviewer-a",
        nonce="nonce-atomic-reviewer-a-0001",
    )
    attestation_b = sign_review_attestation(
        private_key=private_b, key_id="reviewer-key-b", pack_id="sealed-math",
        pack_version="1.0.0", task=task, reviewer_id="reviewer-b",
        nonce="nonce-atomic-reviewer-b-0002",
    )
    attestation_b["signature"] = "A" + attestation_b["signature"][1:]
    used = set()

    with pytest.raises(AttestationError, match="signature"):
        verify_task_review_attestations(
            [attestation_a, attestation_b],
            trust_store=trust,
            pack_id="sealed-math",
            pack_version="1.0.0",
            task=task,
            used_nonces=used,
        )
    assert used == set()


def test_task_verification_rejects_duplicate_declared_reviewers(review_context):
    private, public, task, _ = review_context
    task = copy.deepcopy(task)
    task["oracle"]["review_status"] = "dual_verified"
    task["oracle"]["reviewer_ids"] = ["reviewer-a", "reviewer-a"]
    trust = ReviewerTrustStore({
        "reviewer-key-a": ReviewerKey("reviewer-key-a", "reviewer-a", public),
    })
    with pytest.raises(AttestationError, match="unique reviewer ID"):
        verify_task_review_attestations(
            [{}, {}],
            trust_store=trust,
            pack_id="sealed-math",
            pack_version="1.0.0",
            task=task,
        )


def test_sqlite_trust_store_register_resolve_revoke_and_persist(tmp_path, review_context):
    private, public, _, _ = review_context
    database = tmp_path / "private" / "reviewers.sqlite3"
    store = SQLiteReviewerTrustStore(database)
    store.register("reviewer-key-a", "reviewer-a", public)

    reopened = SQLiteReviewerTrustStore(database)
    resolved = reopened.resolve("reviewer-key-a")
    assert resolved.reviewer_id == "reviewer-a"
    assert public_key_fingerprint(resolved.public_key) == public_key_fingerprint(public)

    reopened.revoke("reviewer-key-a")
    with pytest.raises(AttestationError, match="revoked"):
        reopened.resolve("reviewer-key-a")
    assert database.stat().st_mode & 0o777 == 0o600
    assert database.parent.stat().st_mode & 0o777 == 0o700


def test_sqlite_trust_store_rejects_duplicate_key_ids(tmp_path, review_context):
    _, public, _, _ = review_context
    store = SQLiteReviewerTrustStore(tmp_path / "reviewers.sqlite3")
    store.register("reviewer-key-a", "reviewer-a", public)
    with pytest.raises(AttestationError, match="already exists"):
        store.register("reviewer-key-a", "reviewer-a", public)


def test_sqlite_replay_store_is_durable_and_atomic(tmp_path):
    database = tmp_path / "replay.sqlite3"
    store = SQLiteReplayStore(database)
    store.consume_many(["nonce-token-durable-0001", "nonce-token-durable-0002"])

    reopened = SQLiteReplayStore(database)
    assert reopened.contains("nonce-token-durable-0001")
    with pytest.raises(AttestationError, match="already been used"):
        reopened.consume_many(["nonce-token-durable-0003", "nonce-token-durable-0001"])
    assert not reopened.contains("nonce-token-durable-0003")


def test_task_verification_uses_persistent_nonce_store(review_context, tmp_path):
    private, public, task, _ = review_context
    task = copy.deepcopy(task)
    task["oracle"]["review_status"] = "human_verified"
    task["oracle"]["reviewer_ids"] = ["reviewer-a"]
    trust = SQLiteReviewerTrustStore(tmp_path / "reviewers.sqlite3")
    trust.register("reviewer-key-a", "reviewer-a", public)
    attestation = make_attestation(private, task)
    replay = SQLiteReplayStore(tmp_path / "replay.sqlite3")

    verify_task_review_attestations(
        [attestation], trust_store=trust, pack_id="sealed-math",
        pack_version="1.0.0", task=task, used_nonces=replay,
    )
    with pytest.raises(AttestationError, match="already been used"):
        verify_task_review_attestations(
            [attestation], trust_store=trust, pack_id="sealed-math",
            pack_version="1.0.0", task=task, used_nonces=replay,
        )



def test_attestation_domain_separator_uses_nul_terminator():
    from model_council.evaluation.reviewer_attestations import _DOMAIN

    assert _DOMAIN.endswith(bytes([0]))
    assert not _DOMAIN.endswith(bytes([92, 48]))


def test_sqlite_replay_store_serializes_concurrent_duplicate_consumption(tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    database = tmp_path / "concurrent-replay.sqlite3"
    stores = [SQLiteReplayStore(database), SQLiteReplayStore(database)]
    barrier = Barrier(2)
    nonce = "nonce-concurrent-replay-00000001"

    def consume(store):
        barrier.wait(timeout=5)
        try:
            store.consume_many([nonce])
            return "consumed"
        except AttestationError:
            return "rejected"

    with ThreadPoolExecutor(max_workers=2) as executor:
        outcomes = list(executor.map(consume, stores))

    assert sorted(outcomes) == ["consumed", "rejected"]
    assert stores[0].contains(nonce)


def test_private_sqlite_connection_context_closes_database(tmp_path):
    import sqlite3

    store = SQLiteReplayStore(tmp_path / "connection-lifecycle.sqlite3")
    with store._connection() as connection:
        assert connection.execute("SELECT 1").fetchone() == (1,)

    with pytest.raises(sqlite3.ProgrammingError, match="closed"):
        connection.execute("SELECT 1")
