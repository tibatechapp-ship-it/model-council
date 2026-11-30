"""Tests for binding transcript evidence to blinded run records."""
from __future__ import annotations

import copy

import pytest

from model_council.domain.models import CouncilStatus
from model_council.engine.results import DeliberationResult
from model_council.engine.transcript import Phase, Transcript
from model_council.evaluation.protocol_evidence import serialize_protocol_evidence
from model_council.evaluation.run_evidence_binding import (
    ProtocolRunBindingError,
    attach_protocol_evidence_to_run,
    create_run_bound_protocol_evidence,
    verify_run_bound_protocol_evidence,
)


def _result() -> DeliberationResult:
    transcript = Transcript()
    transcript.add(
        Phase.POSITION,
        "Model A",
        "A reasoned answer.",
        usage_source="provider_reported",
        usage_status="complete",
        input_tokens="12",
        output_tokens="8",
    )
    return DeliberationResult(
        question="Test question?",
        status=CouncilStatus.COMPLETED,
        members=["Model A"],
        duration_ms=400,
        transcript=transcript,
    )


def _run(label: str = "A") -> dict:
    return {
        "schema_version": 2,
        "run_id": "run-A-0001" if label == "A" else "run-B-0002",
        "pair_id": "pair-0001",
        "task_id": "task-0001",
        "task_version": "1.0.0",
        "pack_id": "pack-0001",
        "pack_version": "1.0.0",
        "system": {
            "blind_label": label,
            "system_fingerprint": "sha256:" + ("a" if label == "A" else "b") * 64,
        },
        "observed": {"artifact_digests": []},
    }


def test_run_bound_evidence_attaches_and_verifies_against_exact_run():
    run = _run()
    document = serialize_protocol_evidence(_result())
    attached = attach_protocol_evidence_to_run(run, document)
    assert run["observed"]["artifact_digests"] == []
    assert attached["run_record"]["observed"]["artifact_digests"] == [
        attached["bound_evidence"]["binding_sha256"]
    ]
    result = verify_run_bound_protocol_evidence(
        attached["bound_evidence"], attached["run_record"]
    )
    assert result["valid"] is True
    assert result["run_id"] == "run-A-0001"
    assert result["blind_label"] == "A"
    assert result["telemetry_events"] == 1


def test_binding_rejects_a_different_run_or_blind_label():
    attached = attach_protocol_evidence_to_run(
        _run("A"), serialize_protocol_evidence(_result())
    )
    other = _run("B")
    other["observed"]["artifact_digests"] = attached["run_record"]["observed"][
        "artifact_digests"
    ]
    with pytest.raises(ProtocolRunBindingError, match="identity does not match"):
        verify_run_bound_protocol_evidence(attached["bound_evidence"], other)


def test_binding_rejects_tampered_evidence_even_if_run_digest_is_unchanged():
    attached = attach_protocol_evidence_to_run(
        _run(), serialize_protocol_evidence(_result())
    )
    changed = copy.deepcopy(attached["bound_evidence"])
    changed["payload"]["protocol_evidence"]["payload"]["events"][0][
        "content"
    ] = "tampered"
    with pytest.raises(ProtocolRunBindingError, match="binding digest mismatch"):
        verify_run_bound_protocol_evidence(changed, attached["run_record"])


def test_binding_requires_its_digest_to_be_listed_in_run_artifacts():
    attached = attach_protocol_evidence_to_run(
        _run(), serialize_protocol_evidence(_result())
    )
    attached["run_record"]["observed"]["artifact_digests"] = []
    with pytest.raises(ProtocolRunBindingError, match="does not reference"):
        verify_run_bound_protocol_evidence(
            attached["bound_evidence"], attached["run_record"]
        )


def test_binding_rejects_duplicate_attachment():
    attached = attach_protocol_evidence_to_run(
        _run(), serialize_protocol_evidence(_result())
    )
    with pytest.raises(ProtocolRunBindingError, match="already attached"):
        attach_protocol_evidence_to_run(
            attached["run_record"], serialize_protocol_evidence(_result())
        )


def test_binding_requires_v2_run_identity():
    run = _run()
    run["schema_version"] = 1
    with pytest.raises(ProtocolRunBindingError, match="schema_version 2"):
        create_run_bound_protocol_evidence(serialize_protocol_evidence(_result()), run)


def test_run_binding_rejects_duplicate_keys_in_protocol_json():
    duplicate_document = (
        '{"payload": {}, "payload": {}, "payload_sha256": "sha256:'
        + "0" * 64
        + '"}'
    )
    with pytest.raises(ProtocolRunBindingError, match="duplicate JSON object key"):
        create_run_bound_protocol_evidence(duplicate_document, _run())
