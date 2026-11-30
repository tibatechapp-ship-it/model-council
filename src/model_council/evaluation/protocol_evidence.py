"""Sealed, portable evidence sidecars for council transcript telemetry.

These artifacts preserve protocol outputs and observed provider metadata. They
are not benchmark run records and do not establish execution isolation.
"""
from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Mapping
from typing import Any

from model_council.engine.results import DeliberationResult

_DIGEST_RE = re.compile(r"^sha256:[0-9a-f]{64}$")
_TOKEN_RE = re.compile(r"^(0|[1-9][0-9]*)$")
_PAYLOAD_KEYS = {
    "schema_version",
    "kind",
    "council_id",
    "created_at",
    "status",
    "duration_ms",
    "members",
    "events",
}
_EVENT_KEYS = {
    "sequence",
    "phase",
    "round_number",
    "actor",
    "pseudonym",
    "content",
    "content_sha256",
    "meta",
}


class ProtocolEvidenceError(ValueError):
    """Malformed, inconsistent, or tampered protocol evidence."""


def _canonical_json(value: Any) -> bytes:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")


def _sha256(value: bytes) -> str:
    return "sha256:" + hashlib.sha256(value).hexdigest()


def _validate_telemetry(meta: Mapping[str, Any], *, label: str) -> None:
    status = meta.get("usage_status")
    if status is None:
        if any(key in meta for key in ("input_tokens", "output_tokens")):
            raise ProtocolEvidenceError(
                f"{label}: token counts require an explicit usage_status."
            )
        return
    if status not in {"complete", "partial", "unavailable"}:
        raise ProtocolEvidenceError(f"{label}: invalid usage_status.")
    source = meta.get("usage_source")
    if status == "unavailable":
        if source != "unavailable":
            raise ProtocolEvidenceError(
                f"{label}: unavailable usage must have unavailable source."
            )
    elif source != "provider_reported":
        raise ProtocolEvidenceError(
            f"{label}: reported token counts require provider_reported source."
        )
    present = []
    for key in ("input_tokens", "output_tokens"):
        value = meta.get(key)
        if value is not None:
            if not isinstance(value, str) or not _TOKEN_RE.fullmatch(value):
                raise ProtocolEvidenceError(
                    f"{label}: {key} must be a non-negative integer string."
                )
            present.append(key)
    expected = {
        "complete": 2,
        "partial": 1,
        "unavailable": 0,
    }[status]
    if len(present) != expected:
        raise ProtocolEvidenceError(
            f"{label}: usage_status does not match available token counts."
        )


def build_protocol_evidence(result: DeliberationResult) -> dict[str, Any]:
    """Build a deterministic SHA-256 sealed sidecar from a deliberation result."""
    events = []
    for sequence, event in enumerate(result.transcript.events, start=1):
        meta = dict(event.meta)
        _validate_telemetry(meta, label=f"event {sequence}")
        content = event.content
        events.append(
            {
                "sequence": sequence,
                "phase": event.phase.value,
                "round_number": event.round_number,
                "actor": event.actor,
                "pseudonym": event.pseudonym,
                "content": content,
                "content_sha256": _sha256(content.encode("utf-8")),
                "meta": meta,
            }
        )
    payload = {
        "schema_version": 1,
        "kind": "protocol-telemetry-evidence",
        "council_id": result.council_id,
        "created_at": result.created_at.isoformat(),
        "status": result.status.value,
        "duration_ms": result.duration_ms,
        "members": list(result.members),
        "events": events,
    }
    return {
        "payload": payload,
        "payload_sha256": _sha256(_canonical_json(payload)),
    }


def serialize_protocol_evidence(result: DeliberationResult) -> str:
    """Return canonical JSON suitable for storage in an operator-controlled store."""
    return _canonical_json(build_protocol_evidence(result)).decode("utf-8")


def _reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    value: dict[str, Any] = {}
    for key, item in pairs:
        if key in value:
            raise ProtocolEvidenceError(f"duplicate JSON key: {key}")
        value[key] = item
    return value


def verify_protocol_evidence(document: str | Mapping[str, Any]) -> dict[str, Any]:
    """Verify envelope digest, event digests, structure, and telemetry semantics."""
    if isinstance(document, str):
        try:
            envelope = json.loads(document, object_pairs_hook=_reject_duplicate_keys)
        except ProtocolEvidenceError:
            raise
        except (json.JSONDecodeError, TypeError) as exc:
            raise ProtocolEvidenceError(f"invalid evidence JSON: {exc}") from exc
    elif isinstance(document, Mapping):
        envelope = dict(document)
    else:
        raise ProtocolEvidenceError("evidence must be JSON text or an object")
    if not isinstance(envelope, dict) or set(envelope) != {"payload", "payload_sha256"}:
        raise ProtocolEvidenceError("evidence envelope has unexpected or missing fields")
    payload = envelope["payload"]
    if not isinstance(payload, dict) or set(payload) != _PAYLOAD_KEYS:
        raise ProtocolEvidenceError("evidence payload has unexpected or missing fields")
    digest = envelope["payload_sha256"]
    if not isinstance(digest, str) or not _DIGEST_RE.fullmatch(digest):
        raise ProtocolEvidenceError("payload_sha256 must be a lowercase SHA-256 digest")
    if _sha256(_canonical_json(payload)) != digest:
        raise ProtocolEvidenceError("protocol evidence payload digest mismatch")
    if (
        type(payload["schema_version"]) is not int
        or payload["schema_version"] != 1
        or payload["kind"] != "protocol-telemetry-evidence"
    ):
        raise ProtocolEvidenceError("unsupported protocol evidence schema or kind")
    if not isinstance(payload["council_id"], str) or not payload["council_id"]:
        raise ProtocolEvidenceError("council_id must be a non-empty string")
    if not isinstance(payload["created_at"], str) or not payload["created_at"]:
        raise ProtocolEvidenceError("created_at must be a non-empty ISO timestamp")
    if payload["status"] not in {
        "pending",
        "running",
        "completed",
        "partial",
        "failed",
    }:
        raise ProtocolEvidenceError("invalid deliberation status")
    if (
        isinstance(payload["duration_ms"], bool)
        or not isinstance(payload["duration_ms"], int)
        or payload["duration_ms"] < 0
    ):
        raise ProtocolEvidenceError("duration_ms must be a non-negative integer")
    if not isinstance(payload["members"], list) or not all(
        isinstance(member, str) for member in payload["members"]
    ):
        raise ProtocolEvidenceError("members must be an array of strings")
    if not isinstance(payload["events"], list):
        raise ProtocolEvidenceError("events must be an array")
    for expected_sequence, event in enumerate(payload["events"], start=1):
        if not isinstance(event, dict) or set(event) != _EVENT_KEYS:
            raise ProtocolEvidenceError(f"event {expected_sequence} has unexpected or missing fields")
        if type(event["sequence"]) is not int or event["sequence"] != expected_sequence:
            raise ProtocolEvidenceError("event sequence must be contiguous and one-based")
        if not isinstance(event["content"], str):
            raise ProtocolEvidenceError(f"event {expected_sequence} content must be a string")
        if event["content_sha256"] != _sha256(event["content"].encode("utf-8")):
            raise ProtocolEvidenceError(f"event {expected_sequence} content digest mismatch")
        if not isinstance(event["meta"], dict) or not all(
            isinstance(key, str) and isinstance(value, str)
            for key, value in event["meta"].items()
        ):
            raise ProtocolEvidenceError(f"event {expected_sequence} meta must contain strings")
        _validate_telemetry(event["meta"], label=f"event {expected_sequence}")
    return {
        "valid": True,
        "kind": payload["kind"],
        "council_id": payload["council_id"],
        "event_count": len(payload["events"]),
        "payload_sha256": digest,
        "telemetry_events": sum(
            "usage_status" in event["meta"] for event in payload["events"]
        ),
        "note": (
            "Integrity verification only. This sidecar is not an Oracle-admitted "
            "benchmark run, provider billing record, or sandbox attestation."
        ),
    }
