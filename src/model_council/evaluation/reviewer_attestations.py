"""Ed25519 attestations binding oracle reviews to immutable task and evidence metadata."""

from __future__ import annotations

import base64
import binascii
import hashlib
import json
import re
import sqlite3
from collections.abc import Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

try:
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import (
        Ed25519PrivateKey,
        Ed25519PublicKey,
    )
except ImportError as exc:  # pragma: no cover - exercised in minimal installs
    raise ImportError(
        "Review attestations require the 'cryptography' package; install model-council with its core dependencies."
    ) from exc

_KEY_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{2,127}$")
_DIGEST = re.compile(r"^sha256:[a-f0-9]{64}$")
_NONCE = re.compile(r"^[A-Za-z0-9_-]{22,128}$")
_REVIEW_EVIDENCE_REF = re.compile(r"^review-artifact://[A-Za-z0-9][A-Za-z0-9._-]{7,127}$")
_DOMAIN = b"MODEL-COUNCIL-ORACLE-REVIEW-ATTESTATION-V1\0"


class AttestationError(ValueError):
    """A review attestation is malformed, untrusted, or invalid."""


@dataclass(frozen=True)
class ReviewerKey:
    key_id: str
    reviewer_id: str
    public_key: Ed25519PublicKey
    revoked: bool = False


class ReviewerTrustStore:
    """Explicit allow-list of reviewer public keys and revocation state."""

    def __init__(self, keys: Mapping[str, ReviewerKey]) -> None:
        normalized: dict[str, ReviewerKey] = {}
        for key_id, record in keys.items():
            if not _KEY_ID.fullmatch(key_id) or key_id != record.key_id:
                raise AttestationError("trust-store key IDs must be valid and match their records")
            if key_id in normalized:
                raise AttestationError("duplicate reviewer key ID")
            normalized[key_id] = record
        self._keys = normalized

    def resolve(self, key_id: str) -> ReviewerKey:
        record = self._keys.get(key_id)
        if record is None:
            raise AttestationError("reviewer key is not trusted")
        if record.revoked:
            raise AttestationError("reviewer key has been revoked")
        return record


def _canonical_payload(payload: Mapping[str, Any]) -> bytes:
    try:
        encoded = json.dumps(
            dict(payload),
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
            allow_nan=False,
        ).encode("utf-8")
    except (TypeError, ValueError, UnicodeError) as exc:
        raise AttestationError("attestation payload is not canonical JSON data") from exc
    return _DOMAIN + encoded


def _required_text(value: Any, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise AttestationError(f"{field} must be a non-empty string")
    return value


def build_review_payload(
    *,
    pack_id: str,
    pack_version: str,
    task: Mapping[str, Any],
    reviewer_id: str,
    nonce: str,
) -> dict[str, str]:
    oracle = task.get("oracle")
    if not isinstance(oracle, Mapping):
        raise AttestationError("task oracle metadata is required")
    reviewer_id = _required_text(reviewer_id, "reviewer_id")
    if reviewer_id == task.get("author_id"):
        raise AttestationError("task authors cannot attest their own oracle")
    review_status = oracle.get("review_status")
    if not isinstance(review_status, str) or review_status not in {
        "human_verified", "dual_verified"
    }:
        raise AttestationError("oracle review_status is missing or unsupported")
    declared_reviewers = oracle.get("reviewer_ids")
    if (
        not isinstance(declared_reviewers, list)
        or not declared_reviewers
        or any(
            not isinstance(item, str) or not item.strip()
            for item in declared_reviewers
        )
        or len(declared_reviewers) != len(set(declared_reviewers))
    ):
        raise AttestationError("oracle reviewer_ids must be unique non-empty strings")
    if review_status == "dual_verified" and len(declared_reviewers) < 2:
        raise AttestationError("dual_verified requires at least two reviewers")
    if reviewer_id not in declared_reviewers:
        raise AttestationError("signing reviewer is not declared for this task")
    if not isinstance(nonce, str) or not _NONCE.fullmatch(nonce):
        raise AttestationError("nonce must be a unique URL-safe token of at least 22 characters")

    digest = _required_text(oracle.get("review_evidence_digest"), "review_evidence_digest")
    if not _DIGEST.fullmatch(digest):
        raise AttestationError("review evidence digest must be a lowercase SHA-256 digest")
    reference = _required_text(oracle.get("review_evidence_ref"), "review_evidence_ref")
    if not _REVIEW_EVIDENCE_REF.fullmatch(reference):
        raise AttestationError("review evidence reference must use a valid review-artifact URI")
    reviewed_at = _required_text(oracle.get("reviewed_at"), "reviewed_at")
    try:
        parsed_reviewed_at = datetime.fromisoformat(reviewed_at.replace("Z", "+00:00"))
    except ValueError as exc:
        raise AttestationError("reviewed_at must be an ISO-8601 timestamp") from exc
    if parsed_reviewed_at.tzinfo is None:
        raise AttestationError("reviewed_at must include a timezone")

    review_method = _required_text(oracle.get("review_method"), "review_method")
    if review_method not in {
        "exact_recomputation", "executable_reproduction", "formal_checker",
        "source_crosscheck", "expert_adjudication",
    }:
        raise AttestationError("review_method is unsupported")
    reviewer_set_digest = hashlib.sha256(
        json.dumps(
            sorted(declared_reviewers),
            ensure_ascii=False,
            separators=(",", ":"),
        ).encode("utf-8")
    ).hexdigest()

    return {
        "schema": "model-council.oracle-review.v2",
        "review_status": review_status,
        "reviewer_set_digest": reviewer_set_digest,
        "pack_id": _required_text(pack_id, "pack_id"),
        "pack_version": _required_text(pack_version, "pack_version"),
        "task_id": _required_text(task.get("task_id"), "task_id"),
        "task_version": _required_text(task.get("task_version"), "task_version"),
        "author_id": _required_text(task.get("author_id"), "author_id"),
        "reviewer_id": reviewer_id,
        "reviewed_at": reviewed_at,
        "review_method": review_method,
        "review_evidence_ref": reference,
        "review_evidence_digest": digest,
        "nonce": nonce,
    }


def sign_review_attestation(
    *,
    private_key: Ed25519PrivateKey,
    key_id: str,
    pack_id: str,
    pack_version: str,
    task: Mapping[str, Any],
    reviewer_id: str,
    nonce: str,
) -> dict[str, str]:
    """Create an attestation; private-key custody remains with the reviewer."""
    if not _KEY_ID.fullmatch(key_id):
        raise AttestationError("invalid reviewer key ID")
    payload = build_review_payload(
        pack_id=pack_id,
        pack_version=pack_version,
        task=task,
        reviewer_id=reviewer_id,
        nonce=nonce,
    )
    signature = private_key.sign(_canonical_payload(payload))
    return {
        "key_id": key_id,
        "payload": base64.urlsafe_b64encode(
            json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        ).decode("ascii").rstrip("="),
        "signature": base64.urlsafe_b64encode(signature).decode("ascii").rstrip("="),
    }


def verify_review_attestation(
    attestation: Mapping[str, Any],
    *,
    trust_store: ReviewerTrustStore,
    pack_id: str,
    pack_version: str,
    task: Mapping[str, Any],
    used_nonces: set[str] | None = None,
) -> dict[str, str]:
    """Verify signature, trusted reviewer, exact task binding, and optional replay cache.

    Persist used_nonces transactionally in the evaluation service for replay protection
    across processes and restarts. A process-local set is not a durable replay database.
    """
    if not isinstance(attestation, Mapping):
        raise AttestationError("attestation must be an object")
    key_id = _required_text(attestation.get("key_id"), "key_id")
    record = trust_store.resolve(key_id)
    payload_token = _required_text(attestation.get("payload"), "payload")
    signature_token = _required_text(attestation.get("signature"), "signature")
    try:
        payload_bytes = base64.b64decode(
            payload_token + "=" * (-len(payload_token) % 4), altchars=b"-_", validate=True
        )
        signature = base64.b64decode(
            signature_token + "=" * (-len(signature_token) % 4), altchars=b"-_", validate=True
        )
        payload = json.loads(payload_bytes)
    except (binascii.Error, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise AttestationError("attestation payload or signature is malformed") from exc
    if not isinstance(payload, dict) or len(signature) != 64:
        raise AttestationError("attestation payload or Ed25519 signature has invalid shape")
    if payload_bytes != json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8"):
        raise AttestationError("attestation payload is not canonically encoded")
    if payload.get("reviewer_id") != record.reviewer_id:
        raise AttestationError("signing key does not belong to the declared reviewer")

    expected = build_review_payload(
        pack_id=pack_id,
        pack_version=pack_version,
        task=task,
        reviewer_id=record.reviewer_id,
        nonce=payload.get("nonce"),
    )
    if payload != expected:
        raise AttestationError("attestation is not bound to the supplied task, pack, or evidence")
    try:
        record.public_key.verify(signature, _DOMAIN + payload_bytes)
    except InvalidSignature as exc:
        raise AttestationError("reviewer signature is invalid") from exc

    nonce = payload["nonce"]
    if used_nonces is not None:
        if nonce in used_nonces:
            raise AttestationError("attestation nonce has already been used")
        used_nonces.add(nonce)
    return payload


def public_key_fingerprint(public_key: Ed25519PublicKey) -> str:
    """Return a stable SHA-256 fingerprint for out-of-band key registration."""
    from cryptography.hazmat.primitives import serialization

    raw = public_key.public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )
    return "sha256:" + hashlib.sha256(raw).hexdigest()



def verify_task_review_attestations(
    attestations: Sequence[Mapping[str, Any]],
    *,
    trust_store: ReviewerTrustStore,
    pack_id: str,
    pack_version: str,
    task: Mapping[str, Any],
    used_nonces: Any | None = None,
) -> list[dict[str, str]]:
    """Verify the complete reviewer set required by a task's oracle review status."""
    oracle = task.get("oracle")
    if not isinstance(oracle, Mapping):
        raise AttestationError("task oracle metadata is required")
    review_status = oracle.get("review_status")
    if not isinstance(review_status, str) or review_status not in {"human_verified", "dual_verified"}:
        raise AttestationError("oracle review_status is missing or unsupported")
    declared = oracle.get("reviewer_ids")
    if (
        not isinstance(declared, list)
        or not declared
        or any(not isinstance(item, str) or not item.strip() for item in declared)
        or len(declared) != len(set(declared))
    ):
        raise AttestationError(
            "task must declare a non-empty, unique reviewer ID list"
        )
    required_count = 2 if review_status == "dual_verified" else 1
    if len(declared) < required_count:
        raise AttestationError("oracle review status requires more distinct reviewers")
    if not isinstance(attestations, Sequence) or isinstance(attestations, (str, bytes)):
        raise AttestationError("attestations must be a sequence")
    if len(attestations) != len(declared):
        raise AttestationError("every declared reviewer must provide exactly one attestation")

    if used_nonces is not None and not isinstance(used_nonces, set):
        if not callable(getattr(used_nonces, "consume_many", None)):
            raise AttestationError(
                "used_nonces must be a set or provide atomic consume_many"
            )
    verified: list[dict[str, str]] = []
    reviewers: set[str] = set()
    # Verify the complete batch against a private copy. A later invalid
    # attestation must not partially consume the caller's in-memory nonce set.
    nonce_store = set(used_nonces) if isinstance(used_nonces, set) else set()
    for attestation in attestations:
        payload = verify_review_attestation(
            attestation,
            trust_store=trust_store,
            pack_id=pack_id,
            pack_version=pack_version,
            task=task,
            used_nonces=nonce_store,
        )
        reviewer_id = payload["reviewer_id"]
        if reviewer_id in reviewers:
            raise AttestationError("duplicate reviewer attestation")
        reviewers.add(reviewer_id)
        verified.append(payload)

    if reviewers != set(declared):
        raise AttestationError("attestations do not cover the exact declared reviewer set")
    if len(reviewers) < required_count:
        raise AttestationError("insufficient distinct reviewer attestations")
    nonces = [payload["nonce"] for payload in verified]
    if isinstance(used_nonces, set):
        used_nonces.update(nonces)
    elif used_nonces is not None:
        used_nonces.consume_many(nonces)
    return verified



class _PrivateSQLiteStore:
    """Small private SQLite base for reviewer trust and replay state."""

    def __init__(self, database: str | Path) -> None:
        self.database = Path(database).expanduser()
        self.database.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        if self.database.parent.is_symlink():
            raise AttestationError("SQLite state directory must not be a symlink")
        try:
            self.database.parent.chmod(0o700)
        except OSError as exc:
            raise AttestationError("cannot restrict SQLite state directory permissions") from exc
        if self.database.is_symlink():
            raise AttestationError("SQLite database must not be a symlink")
        with self._connection() as connection:
            connection.execute("PRAGMA journal_mode=DELETE")
            connection.execute("PRAGMA synchronous=FULL")
        try:
            self.database.chmod(0o600)
        except OSError as exc:
            raise AttestationError("cannot restrict SQLite database permissions") from exc

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.database, timeout=10, isolation_level=None)
        connection.execute("PRAGMA foreign_keys=ON")
        connection.execute("PRAGMA busy_timeout=10000")
        return connection

    @contextmanager
    def _connection(self):
        """Yield a connection and always close it, including exceptional paths."""
        connection = self._connect()
        try:
            yield connection
        except BaseException:
            if connection.in_transaction:
                connection.rollback()
            raise
        finally:
            connection.close()


class SQLiteReviewerTrustStore(_PrivateSQLiteStore):
    """Persistent operator-managed Ed25519 public-key allow-list and revocation ledger."""

    def __init__(self, database: str | Path) -> None:
        super().__init__(database)
        with self._connection() as connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS reviewer_keys (
                    key_id TEXT PRIMARY KEY,
                    reviewer_id TEXT NOT NULL,
                    public_key BLOB NOT NULL CHECK(length(public_key) = 32),
                    created_at TEXT NOT NULL,
                    revoked_at TEXT
                )
                """
            )
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS key_audit (
                    event_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    key_id TEXT NOT NULL,
                    event TEXT NOT NULL CHECK(event IN ('registered', 'revoked')),
                    occurred_at TEXT NOT NULL
                )
                """
            )

    def register(self, key_id: str, reviewer_id: str, public_key: Ed25519PublicKey) -> None:
        if not _KEY_ID.fullmatch(key_id):
            raise AttestationError("invalid reviewer key ID")
        reviewer_id = _required_text(reviewer_id, "reviewer_id")
        from cryptography.hazmat.primitives import serialization

        raw = public_key.public_bytes(
            encoding=serialization.Encoding.Raw,
            format=serialization.PublicFormat.Raw,
        )
        now = datetime.now().astimezone().isoformat()
        try:
            with self._connection() as connection:
                connection.execute("BEGIN IMMEDIATE")
                connection.execute(
                    "INSERT INTO reviewer_keys(key_id, reviewer_id, public_key, created_at) VALUES (?, ?, ?, ?)",
                    (key_id, reviewer_id, raw, now),
                )
                connection.execute(
                    "INSERT INTO key_audit(key_id, event, occurred_at) VALUES (?, 'registered', ?)",
                    (key_id, now),
                )
                connection.commit()
        except sqlite3.IntegrityError as exc:
            raise AttestationError("reviewer key ID already exists; use a new ID for key rotation") from exc
        self.database.chmod(0o600)

    def revoke(self, key_id: str) -> None:
        now = datetime.now().astimezone().isoformat()
        with self._connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            cursor = connection.execute(
                "UPDATE reviewer_keys SET revoked_at = ? WHERE key_id = ? AND revoked_at IS NULL",
                (now, key_id),
            )
            if cursor.rowcount != 1:
                connection.rollback()
                raise AttestationError("reviewer key is unknown or already revoked")
            connection.execute(
                "INSERT INTO key_audit(key_id, event, occurred_at) VALUES (?, 'revoked', ?)",
                (key_id, now),
            )
            connection.commit()

    def resolve(self, key_id: str) -> ReviewerKey:
        with self._connection() as connection:
            row = connection.execute(
                "SELECT reviewer_id, public_key, revoked_at FROM reviewer_keys WHERE key_id = ?",
                (key_id,),
            ).fetchone()
        if row is None:
            raise AttestationError("reviewer key is not trusted")
        reviewer_id, raw_key, revoked_at = row
        if revoked_at is not None:
            raise AttestationError("reviewer key has been revoked")
        return ReviewerKey(key_id, reviewer_id, Ed25519PublicKey.from_public_bytes(raw_key))


class SQLiteReplayStore(_PrivateSQLiteStore):
    """Persistent atomic nonce-consumption ledger for attestation replay protection."""

    def __init__(self, database: str | Path) -> None:
        super().__init__(database)
        with self._connection() as connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS consumed_nonces (
                    nonce TEXT PRIMARY KEY,
                    consumed_at TEXT NOT NULL
                )
                """
            )

    def consume_many(self, nonces: Sequence[str]) -> None:
        if not nonces or len(nonces) != len(set(nonces)):
            raise AttestationError("nonce batch must be non-empty and unique")
        now = datetime.now().astimezone().isoformat()
        try:
            with self._connection() as connection:
                connection.execute("BEGIN IMMEDIATE")
                connection.executemany(
                    "INSERT INTO consumed_nonces(nonce, consumed_at) VALUES (?, ?)",
                    [(nonce, now) for nonce in nonces],
                )
                connection.commit()
        except sqlite3.IntegrityError as exc:
            raise AttestationError("attestation nonce has already been used") from exc

    def contains(self, nonce: str) -> bool:
        with self._connection() as connection:
            row = connection.execute(
                "SELECT 1 FROM consumed_nonces WHERE nonce = ?", (nonce,)
            ).fetchone()
        return row is not None
