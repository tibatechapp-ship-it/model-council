"""Fail-closed gate for reviewed oracle evidence and reviewer attestations.

Approval means the task's declared evidence exists, matches its digest, and has
the required trusted reviewer signatures. It does not certify that the oracle
is scientifically correct or that the reviewers are competent.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from typing import Any

from model_council.evaluation.artifact_validation import (
    ArtifactValidationError,
    validate_task_pack_data,
)
from model_council.evaluation.evidence_registry import (
    EvidenceIntegrityError,
    EvidenceNotFoundError,
    EvidenceRegistryError,
    LocalEvidenceRegistry,
)
from model_council.evaluation.reviewer_attestations import (
    AttestationError,
    ReviewerTrustStore,
    verify_task_review_attestations,
)


@dataclass(frozen=True)
class OracleGateDecision:
    """Machine-readable, fail-closed decision for one task oracle."""

    approved: bool
    status: str
    reason_code: str
    pack_id: str
    pack_version: str
    task_id: str
    evidence_digest: str | None = None
    verified_reviewer_ids: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        result = asdict(self)
        result["verified_reviewer_ids"] = list(self.verified_reviewer_ids)
        return result


def evaluate_oracle_gate(
    task_pack: Mapping[str, Any],
    *,
    task_id: str,
    attestations: Sequence[Mapping[str, Any]],
    evidence_registry: LocalEvidenceRegistry,
    trust_store: ReviewerTrustStore,
    replay_store: Any,
    used_nonces: set[str] | None = None,
) -> OracleGateDecision:
    """Approve only when pack, evidence bytes, signatures and replay state verify.

    The replay store must provide atomic `consume_many(nonces)`. Without an
    in-memory `used_nonces` collector, this function consumes durable replay
    state immediately. When a collector is supplied, durable consumption is
    deliberately deferred to the campaign caller, which must atomically consume
    the complete batch after all pairs pass. This gate does not grade model
    outputs, infer correctness from model consensus, or replace independent
    human review.
    """
    pack_id = str(task_pack.get("pack_id", ""))
    pack_version = str(task_pack.get("pack_version", ""))
    base = {
        "pack_id": pack_id,
        "pack_version": pack_version,
        "task_id": task_id,
    }

    try:
        validate_task_pack_data(dict(task_pack))
    except (ArtifactValidationError, TypeError, KeyError):
        return OracleGateDecision(False, "rejected", "invalid_task_pack", **base)

    matches = [
        task for task in task_pack["tasks"]
        if task.get("task_id") == task_id
    ]
    if len(matches) != 1:
        return OracleGateDecision(False, "rejected", "task_not_found_or_ambiguous", **base)

    task = matches[0]
    oracle = task["oracle"]
    evidence_digest = oracle["review_evidence_digest"]
    try:
        evidence_registry.get(oracle["review_evidence_ref"], evidence_digest)
    except EvidenceIntegrityError:
        return OracleGateDecision(
            False, "rejected", "evidence_digest_mismatch", **base,
            evidence_digest=evidence_digest,
        )
    except EvidenceNotFoundError:
        return OracleGateDecision(
            False, "rejected", "evidence_not_found", **base,
            evidence_digest=evidence_digest,
        )
    except EvidenceRegistryError:
        return OracleGateDecision(
            False, "rejected", "evidence_registry_error", **base,
            evidence_digest=evidence_digest,
        )

    try:
        if used_nonces is None:
            # Standalone admission consumes durable replay state immediately.
            verified = verify_task_review_attestations(
                attestations,
                trust_store=trust_store,
                pack_id=pack_id,
                pack_version=pack_version,
                task=task,
                used_nonces=replay_store,
            )
        else:
            # Campaign admission supplies a collector and commits the complete
            # nonce batch only after every run pair has passed preflight.
            if not isinstance(used_nonces, set):
                raise AttestationError("used_nonces must be an in-memory set")
            verified = verify_task_review_attestations(
                attestations,
                trust_store=trust_store,
                pack_id=pack_id,
                pack_version=pack_version,
                task=task,
                used_nonces=set(used_nonces),
            )
            contains = getattr(replay_store, "contains", None)
            if callable(contains) and any(
                contains(item["nonce"]) for item in verified
            ):
                raise AttestationError("attestation nonce has already been used")
            used_nonces.update(item["nonce"] for item in verified)
    except AttestationError:
        return OracleGateDecision(
            False, "rejected", "review_attestation_invalid", **base,
            evidence_digest=evidence_digest,
        )
    except sqlite3.Error:
        return OracleGateDecision(
            False, "rejected", "trust_or_replay_store_unavailable", **base,
            evidence_digest=evidence_digest,
        )

    return OracleGateDecision(
        True,
        "approved_for_evaluation",
        "evidence_and_review_verified",
        **base,
        evidence_digest=evidence_digest,
        verified_reviewer_ids=tuple(item["reviewer_id"] for item in verified),
    )
