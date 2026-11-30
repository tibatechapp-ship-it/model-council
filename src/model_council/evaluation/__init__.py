"""Independent, blinded evaluation utilities for MODEL-COUNCIL."""

from model_council.evaluation.admitted_pair import (
    EvaluationAdmissionError,
    validate_admitted_run_pair,
)
from model_council.evaluation.evidence_registry import (
    EvidenceIntegrityError,
    EvidenceNotFoundError,
    EvidenceRegistryError,
    LocalEvidenceRegistry,
)
from model_council.evaluation.oracle_gate import OracleGateDecision, evaluate_oracle_gate
from model_council.evaluation.paired import (
    EvaluationError,
    evaluate_jsonl,
    evaluate_records,
)
from model_council.evaluation.reviewer_attestations import (
    AttestationError,
    ReviewerKey,
    ReviewerTrustStore,
    SQLiteReplayStore,
    SQLiteReviewerTrustStore,
    build_review_payload,
    public_key_fingerprint,
    sign_review_attestation,
    verify_review_attestation,
    verify_task_review_attestations,
)

__all__ = [
    "AttestationError",
    "EvaluationError",
    "EvaluationAdmissionError",
    "EvidenceIntegrityError",
    "EvidenceNotFoundError",
    "EvidenceRegistryError",
    "LocalEvidenceRegistry",
    "OracleGateDecision",
    "ReviewerKey",
    "ReviewerTrustStore",
    "SQLiteReplayStore",
    "SQLiteReviewerTrustStore",
    "build_review_payload",
    "public_key_fingerprint",
    "sign_review_attestation",
    "verify_review_attestation",
    "verify_task_review_attestations",
    "evaluate_oracle_gate",
    "validate_admitted_run_pair",
    "evaluate_jsonl",
    "evaluate_records",
]
