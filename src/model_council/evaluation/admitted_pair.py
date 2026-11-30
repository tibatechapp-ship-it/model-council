"""Admission-enforced validation for blinded evaluation run pairs.

This is the guarded entry point for run-pair admission. The lower-level
validate_run_pair_data function remains an integrity/comparability validator;
callers requiring oracle-backed evaluation must use this function.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from model_council.evaluation.artifact_validation import (
    ArtifactValidationError,
    validate_run_pair_data,
)
from model_council.evaluation.evidence_registry import LocalEvidenceRegistry
from model_council.evaluation.oracle_gate import (
    OracleGateDecision,
    evaluate_oracle_gate,
)
from model_council.evaluation.reviewer_attestations import ReviewerTrustStore


class BudgetVerificationError(ArtifactValidationError):
    """Raised when one or more runtime budgets cannot be verified."""

    def __init__(self, verification: Mapping[str, Any]) -> None:
        self.verification = dict(verification)
        super().__init__(
            "grading blocked: runtime budget verification is "
            f"{verification.get('status', 'unknown')}"
        )


class EvaluationAdmissionError(ArtifactValidationError):
    """Raised when a run pair cannot be admitted against a reviewed oracle."""

    def __init__(self, decision: OracleGateDecision) -> None:
        self.decision = decision
        super().__init__(
            "oracle admission rejected: "
            f"{decision.reason_code} (task_id={decision.task_id!r})"
        )


def validate_admitted_run_pair(
    left: Mapping[str, Any],
    right: Mapping[str, Any],
    task_pack: Mapping[str, Any],
    *,
    attestations: Sequence[Mapping[str, Any]],
    evidence_registry: LocalEvidenceRegistry,
    trust_store: ReviewerTrustStore,
    replay_store: Any,
) -> dict[str, Any]:
    """Validate pair comparability and require oracle admission before grading.

    Pair/pack/task version checks run before consuming reviewer nonces. The
    oracle gate then verifies evidence integrity, trusted signatures, and
    persistent replay state. A rejected gate raises EvaluationAdmissionError;
    no admitted result is returned.
    """
    pair = validate_run_pair_data(dict(left), dict(right), dict(task_pack))
    if pair["budget_verification"]["status"] != "verified":
        raise BudgetVerificationError(pair["budget_verification"])
    task_id = str(left["task_id"])
    decision = evaluate_oracle_gate(
        task_pack,
        task_id=task_id,
        attestations=attestations,
        evidence_registry=evidence_registry,
        trust_store=trust_store,
        replay_store=replay_store,
    )
    if not decision.approved:
        raise EvaluationAdmissionError(decision)
    return {
        "valid": True,
        "kind": "admitted-run-pair",
        "pair": pair,
        "oracle_admission": decision.to_dict(),
        "budget_verification": pair["budget_verification"],
        "grading_authorized": True,
    }
