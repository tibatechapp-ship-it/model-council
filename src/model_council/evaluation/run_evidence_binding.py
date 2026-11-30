"""Bind protocol telemetry evidence to a specific blinded evaluation run.

The binding provides integrity and identity matching, not signer authenticity.
Oracle admission must still independently validate the run and evidence custody.
"""
from __future__ import annotations

import copy
import hashlib
import json
import re
from collections.abc import Mapping
from typing import Any

from model_council.evaluation.protocol_evidence import (
    ProtocolEvidenceError,
    verify_protocol_evidence,
)

_BINDING_FIELDS = (
    "run_id",
    "pair_id",
    "task_id",
    "task_version",
    "pack_id",
    "pack_version",
)
_DIGEST_RE = re.compile(r"^sha256:[0-9a-f]{64}$")


class ProtocolRunBindingError(ValueError):
    """Raised when protocol evidence cannot be bound to an evaluation run."""


def _canonical_json(value: Any) -> bytes:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")


def _digest(value: bytes) -> str:
    return "sha256:" + hashlib.sha256(value).hexdigest()


def _reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ProtocolRunBindingError(f"duplicate JSON object key: {key}")
        result[key] = value
    return result


def _run_identity(run_record: Mapping[str, Any]) -> dict[str, str]:
    if type(run_record.get("schema_version")) is not int or run_record.get("schema_version") != 2:
        raise ProtocolRunBindingError("protocol evidence binding requires run schema_version 2")
    system = run_record.get("system")
    if not isinstance(system, Mapping):
        raise ProtocolRunBindingError("run system identity is missing")
    identity: dict[str, str] = {}
    for field in _BINDING_FIELDS:
        value = run_record.get(field)
        if not isinstance(value, str) or not value:
            raise ProtocolRunBindingError(f"run {field} must be a non-empty string")
        identity[field] = value
    label = system.get("blind_label")
    fingerprint = system.get("system_fingerprint")
    if not isinstance(label, str) or label not in {"A", "B"}:
        raise ProtocolRunBindingError("run blind_label must be A or B")
    if not isinstance(fingerprint, str) or not _DIGEST_RE.fullmatch(fingerprint):
        raise ProtocolRunBindingError("run system_fingerprint must be a SHA-256 digest")
    identity["blind_label"] = label
    identity["system_fingerprint"] = fingerprint
    return identity


def create_run_bound_protocol_evidence(
    protocol_document: str | Mapping[str, Any],
    run_record: Mapping[str, Any],
) -> dict[str, Any]:
    """Create a deterministic evidence binding carrying the run's immutable identity."""
    try:
        if isinstance(protocol_document, str):
            verified = verify_protocol_evidence(protocol_document)
            evidence = json.loads(
                protocol_document, object_pairs_hook=_reject_duplicate_keys
            )
        else:
            evidence = dict(protocol_document)
            verified = verify_protocol_evidence(evidence)
    except (json.JSONDecodeError, TypeError, ProtocolEvidenceError) as exc:
        raise ProtocolRunBindingError(f"protocol evidence is invalid: {exc}") from exc
    identity = _run_identity(run_record)
    payload = {
        "schema_version": 1,
        "kind": "protocol-run-evidence-binding",
        "run_binding": identity,
        "protocol_evidence": evidence,
        "protocol_evidence_sha256": _digest(_canonical_json(evidence)),
    }
    return {
        "payload": payload,
        "binding_sha256": _digest(_canonical_json(payload)),
        "protocol_evidence_payload_sha256": verified["payload_sha256"],
    }


def attach_protocol_evidence_to_run(
    run_record: Mapping[str, Any],
    protocol_document: str | Mapping[str, Any],
) -> dict[str, Any]:
    """Return a copied run record with the bound evidence digest in artifact_digests."""
    bound = create_run_bound_protocol_evidence(protocol_document, run_record)
    updated = copy.deepcopy(dict(run_record))
    observed = updated.get("observed")
    if not isinstance(observed, dict):
        raise ProtocolRunBindingError("run observed section must be an object")
    digests = observed.get("artifact_digests")
    if not isinstance(digests, list) or not all(isinstance(item, str) for item in digests):
        raise ProtocolRunBindingError("run observed.artifact_digests must be an array of strings")
    if bound["binding_sha256"] in digests:
        raise ProtocolRunBindingError("protocol evidence binding digest is already attached")
    observed["artifact_digests"] = [*digests, bound["binding_sha256"]]
    return {"run_record": updated, "bound_evidence": bound}


def verify_run_bound_protocol_evidence(
    bound_document: Mapping[str, Any],
    run_record: Mapping[str, Any],
) -> dict[str, Any]:
    """Verify the sidecar digest, embedded evidence, run identity, and run digest reference."""
    if not isinstance(bound_document, Mapping) or set(bound_document) != {
        "payload",
        "binding_sha256",
        "protocol_evidence_payload_sha256",
    }:
        raise ProtocolRunBindingError("binding envelope has unexpected or missing fields")
    payload = bound_document["payload"]
    if not isinstance(payload, Mapping) or set(payload) != {
        "schema_version",
        "kind",
        "run_binding",
        "protocol_evidence",
        "protocol_evidence_sha256",
    }:
        raise ProtocolRunBindingError("binding payload has unexpected or missing fields")
    if type(payload["schema_version"]) is not int or payload["schema_version"] != 1:
        raise ProtocolRunBindingError("unsupported protocol run-binding schema")
    if payload["kind"] != "protocol-run-evidence-binding":
        raise ProtocolRunBindingError("unsupported protocol run-binding kind")
    digest = bound_document["binding_sha256"]
    if not isinstance(digest, str) or not _DIGEST_RE.fullmatch(digest):
        raise ProtocolRunBindingError("binding_sha256 must be a lowercase SHA-256 digest")
    if _digest(_canonical_json(payload)) != digest:
        raise ProtocolRunBindingError("protocol run-binding digest mismatch")
    evidence = payload["protocol_evidence"]
    if not isinstance(evidence, Mapping):
        raise ProtocolRunBindingError("embedded protocol evidence must be an object")
    if _digest(_canonical_json(evidence)) != payload["protocol_evidence_sha256"]:
        raise ProtocolRunBindingError("embedded protocol evidence digest mismatch")
    try:
        verified = verify_protocol_evidence(evidence)
    except ProtocolEvidenceError as exc:
        raise ProtocolRunBindingError(f"embedded protocol evidence is invalid: {exc}") from exc
    if verified["payload_sha256"] != bound_document["protocol_evidence_payload_sha256"]:
        raise ProtocolRunBindingError("embedded protocol evidence payload digest mismatch")
    expected_identity = _run_identity(run_record)
    if payload["run_binding"] != expected_identity:
        raise ProtocolRunBindingError("protocol evidence run identity does not match run record")
    observed = run_record.get("observed")
    if not isinstance(observed, Mapping):
        raise ProtocolRunBindingError("run observed section is missing")
    digests = observed.get("artifact_digests")
    if not isinstance(digests, list) or digest not in digests:
        raise ProtocolRunBindingError("run record does not reference this protocol evidence binding")
    return {
        "valid": True,
        "binding_sha256": digest,
        "protocol_evidence_payload_sha256": verified["payload_sha256"],
        "run_id": expected_identity["run_id"],
        "pair_id": expected_identity["pair_id"],
        "task_id": expected_identity["task_id"],
        "blind_label": expected_identity["blind_label"],
        "event_count": verified["event_count"],
        "telemetry_events": verified["telemetry_events"],
        "note": (
            "Identity and integrity verification only. This does not authenticate "
            "the runner, provider, operator, or evidence custody."
        ),
    }
