"""Independent, blinded evaluation utilities for MODEL-COUNCIL."""

from model_council.evaluation.admitted_pair import (
    EvaluationAdmissionError,
    validate_admitted_run_pair,
)
from model_council.evaluation.benchmark_admission import (
    BenchmarkAdmissionError,
    evaluate_admitted_benchmark,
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
from model_council.evaluation.protocol_evidence import (
    ProtocolEvidenceError,
    build_protocol_evidence,
    serialize_protocol_evidence,
    verify_protocol_evidence,
)
from model_council.evaluation.run_evidence_binding import (
    ProtocolRunBindingError,
    attach_protocol_evidence_to_run,
    create_run_bound_protocol_evidence,
    verify_run_bound_protocol_evidence,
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
    "BenchmarkAdmissionError",
    "EvaluationError",
    "EvaluationAdmissionError",
    "EvidenceIntegrityError",
    "EvidenceNotFoundError",
    "EvidenceRegistryError",
    "LocalEvidenceRegistry",
    "OracleGateDecision",
    "ProtocolEvidenceError",\n    "ProtocolRunBindingError",
    "ReviewerKey",
    "ReviewerTrustStore",
    "SQLiteReplayStore",
    "SQLiteReviewerTrustStore",
    "attach_protocol_evidence_to_run",\n    "create_run_bound_protocol_evidence",\n    "verify_run_bound_protocol_evidence",\n    "build_protocol_evidence",
    "serialize_protocol_evidence",
    "verify_protocol_evidence",
    "build_review_payload",
    "public_key_fingerprint",
    "sign_review_attestation",
    "verify_review_attestation",
    "verify_task_review_attestations",
    "evaluate_oracle_gate",
    "evaluate_admitted_benchmark",
    "validate_admitted_run_pair",
    "evaluate_jsonl",
    "evaluate_records",
]
