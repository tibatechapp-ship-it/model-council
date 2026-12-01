"""Test helpers for binding protocol evidence to v2 evaluation runs."""
from model_council.domain.models import CouncilStatus
from model_council.engine.results import DeliberationResult
from model_council.engine.transcript import Phase, Transcript
from model_council.evaluation.protocol_evidence import serialize_protocol_evidence
from model_council.evaluation.run_evidence_binding import attach_protocol_evidence_to_run


def bind_run(run):
    transcript = Transcript()
    transcript.add(Phase.POSITION, "test-agent", "A deterministic test transcript.")
    result = DeliberationResult(
        question="Evidence binding test",
        status=CouncilStatus.COMPLETED,
        members=["test-agent"],
        duration_ms=1,
        transcript=transcript,
    )
    attached = attach_protocol_evidence_to_run(run, serialize_protocol_evidence(result))
    return attached["run_record"], attached["bound_evidence"]
