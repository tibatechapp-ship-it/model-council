"""Tests for sealed protocol telemetry evidence sidecars."""
from __future__ import annotations

import json

import pytest

from model_council.domain.models import CouncilStatus
from model_council.engine.results import DeliberationResult
from model_council.engine.transcript import Phase, Transcript
from model_council.evaluation.protocol_evidence import (
    ProtocolEvidenceError,
    build_protocol_evidence,
    serialize_protocol_evidence,
    verify_protocol_evidence,
)


def _result() -> DeliberationResult:
    transcript = Transcript()
    transcript.add(
        Phase.POSITION,
        "Model A",
        "A reasoned answer.",
        pseudonym="Member A",
        usage_source="provider_reported",
        usage_status="complete",
        input_tokens="12",
        output_tokens="8",
        provider_request_id="request-123",
        provider_duration_ms="321",
    )
    transcript.add_system_note("Session completed.")
    return DeliberationResult(
        question="Test question?",
        status=CouncilStatus.COMPLETED,
        members=["Model A"],
        duration_ms=400,
        transcript=transcript,
    )


def test_protocol_evidence_is_deterministic_and_verifiable():
    result = _result()
    first = serialize_protocol_evidence(result)
    second = serialize_protocol_evidence(result)
    assert first == second
    verified = verify_protocol_evidence(first)
    assert verified["valid"] is True
    assert verified["event_count"] == 2
    assert verified["telemetry_events"] == 1


def test_event_content_tampering_is_detected():
    envelope = build_protocol_evidence(_result())
    envelope["payload"]["events"][0]["content"] = "altered answer"
    with pytest.raises(ProtocolEvidenceError, match="payload digest mismatch"):
        verify_protocol_evidence(envelope)


def test_event_hash_tampering_is_detected_even_after_envelope_reseal():
    envelope = build_protocol_evidence(_result())
    envelope["payload"]["events"][0]["content"] = "altered answer"
    # Deliberately recompute only the envelope digest; the per-event digest remains stale.
    import hashlib

    canonical = json.dumps(
        envelope["payload"], ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    envelope["payload_sha256"] = "sha256:" + hashlib.sha256(canonical).hexdigest()
    with pytest.raises(ProtocolEvidenceError, match="content digest mismatch"):
        verify_protocol_evidence(envelope)


def test_partial_and_unavailable_usage_are_preserved_without_zero_filling():
    transcript = Transcript()
    transcript.add(
        Phase.POSITION,
        "Partial",
        "Partial output",
        usage_source="provider_reported",
        usage_status="partial",
        input_tokens="9",
    )
    transcript.add(
        Phase.POSITION,
        "Legacy",
        "Legacy output",
        usage_source="unavailable",
        usage_status="unavailable",
    )
    result = DeliberationResult(question="Question?", transcript=transcript)
    envelope = build_protocol_evidence(result)
    events = envelope["payload"]["events"]
    assert events[0]["meta"]["input_tokens"] == "9"
    assert "output_tokens" not in events[0]["meta"]
    assert events[1]["meta"]["usage_status"] == "unavailable"
    assert "input_tokens" not in events[1]["meta"]
    assert verify_protocol_evidence(envelope)["telemetry_events"] == 2


def test_usage_status_mismatch_is_rejected():
    transcript = Transcript()
    transcript.add(
        Phase.POSITION,
        "Broken",
        "Output",
        usage_source="provider_reported",
        usage_status="complete",
        input_tokens="9",
    )
    result = DeliberationResult(question="Question?", transcript=transcript)
    with pytest.raises(ProtocolEvidenceError, match="usage_status does not match"):
        build_protocol_evidence(result)


def test_duplicate_json_keys_are_rejected():
    raw = '{"payload": {}, "payload": {}, "payload_sha256": "sha256:' + "0" * 64 + '"}'
    with pytest.raises(ProtocolEvidenceError, match="duplicate JSON key"):
        verify_protocol_evidence(raw)
