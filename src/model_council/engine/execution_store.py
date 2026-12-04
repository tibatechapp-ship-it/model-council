"""Durable SQLite persistence for execution snapshots and append-only events.

This store is a local persistence boundary, not a tamper-proof audit service.
It never resumes provider work after a process restart.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import stat
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from model_council.engine.execution import (
    ExecutionEvent,
    ExecutionSnapshot,
    ExecutionStatus,
)

SCHEMA_VERSION = 1


def management_plan_hash(plan: Any) -> str:
    """Return a stable SHA-256 identity for a validated management plan."""
    payload = json.dumps(
        plan.model_dump(mode="json"),
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


_HASH_RE = re.compile(r"^[0-9a-f]{64}$")


class ExecutionStoreError(RuntimeError):
    """Raised when durable execution state cannot be safely persisted."""


class SQLiteExecutionStore:
    """Persist lifecycle snapshots and immutable, sequenced event records.

    Each write uses BEGIN IMMEDIATE so event append and snapshot projection
    update commit atomically. Existing event rows are checked before appending,
    preventing a caller from rewriting an earlier event through a newer
    snapshot. Idempotency keys are unique within this database.
    """

    def __init__(self, database_path: str | os.PathLike[str]) -> None:
        raw_path = os.fspath(database_path)
        if raw_path == ":memory:":
            raise ValueError("SQLiteExecutionStore requires a durable file path.")
        self.path = Path(raw_path).expanduser()
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        if os.name == "posix":
            if self.path.parent.is_symlink():
                raise ExecutionStoreError(
                    "Execution-store state directory must not be a symlink."
                )
            if self.path.is_symlink():
                raise ExecutionStoreError(
                    "Execution-store database must not be a symlink."
                )
            try:
                parent_mode = stat.S_IMODE(self.path.parent.stat().st_mode)
                if parent_mode & 0o077 or parent_mode & 0o700 != 0o700:
                    raise PermissionError(
                        "Execution-store state directory must already be private (0700)."
                    )
                if self.path.exists():
                    self.path.chmod(0o600)
            except OSError as exc:
                raise ExecutionStoreError(
                    "Execution-store database and parent directory must remain private."
                ) from exc
        self._initialize()
        if os.name == "posix":
            try:
                self.path.chmod(0o600)
                for suffix in ("-wal", "-shm"):
                    sidecar = Path(str(self.path) + suffix)
                    if sidecar.exists():
                        sidecar.chmod(0o600)
            except OSError as exc:
                raise ExecutionStoreError(
                    "Execution-store database and parent directory must remain private."
                ) from exc

    @contextmanager
    def _connection(self) -> Iterator[sqlite3.Connection]:
        connection = self._connect()
        try:
            yield connection
            if connection.in_transaction:
                connection.commit()
        except Exception:
            if connection.in_transaction:
                connection.rollback()
            raise
        finally:
            connection.close()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(
            self.path, timeout=10.0, isolation_level=None
        )
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA busy_timeout = 10000")
        return connection

    def _initialize(self) -> None:
        with self._connection() as connection:
            connection.execute("PRAGMA journal_mode = WAL")
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS schema_info (
                    singleton INTEGER PRIMARY KEY CHECK (singleton = 1),
                    schema_version INTEGER NOT NULL
                );
                """
            )
            row = connection.execute(
                "SELECT schema_version FROM schema_info WHERE singleton = 1"
            ).fetchone()
            if row is None:
                connection.execute(
                    "INSERT INTO schema_info(singleton, schema_version) VALUES (1, ?)",
                    (SCHEMA_VERSION,),
                )
            elif row["schema_version"] != SCHEMA_VERSION:
                raise ExecutionStoreError(
                    "Unsupported execution-store schema version."
                )
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS executions (
                    execution_id TEXT PRIMARY KEY,
                    idempotency_key TEXT UNIQUE,
                    plan_hash TEXT NOT NULL,
                    plan_version INTEGER NOT NULL CHECK (plan_version >= 1),
                    status TEXT NOT NULL,
                    snapshot_json TEXT NOT NULL,
                    revision INTEGER NOT NULL CHECK (revision >= 1),
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS execution_events (
                    execution_id TEXT NOT NULL,
                    sequence INTEGER NOT NULL CHECK (sequence >= 1),
                    event_type TEXT NOT NULL,
                    event_json TEXT NOT NULL,
                    PRIMARY KEY (execution_id, sequence),
                    FOREIGN KEY (execution_id)
                        REFERENCES executions(execution_id) ON DELETE RESTRICT
                );
                """
            )
        try:
            os.chmod(self.path, 0o600)
        except OSError:
            # Permission hardening is best-effort on platforms without POSIX modes.
            pass

    @staticmethod
    def _json(value: Any) -> str:
        if hasattr(value, "model_dump"):
            value = value.model_dump(mode="json")
        return json.dumps(
            value, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
            allow_nan=False,
        )

    @staticmethod
    def _validate_metadata(plan_hash: str, plan_version: int) -> None:
        if not _HASH_RE.fullmatch(plan_hash):
            raise ValueError("plan_hash must be a lowercase SHA-256 hex digest.")
        if (
            isinstance(plan_version, bool)
            or not isinstance(plan_version, int)
            or plan_version < 1
        ):
            raise ValueError("plan_version must be a positive integer.")

    @staticmethod
    def _validate_events(snapshot: ExecutionSnapshot) -> None:
        sequences = [event.sequence for event in snapshot.events]
        if sequences != list(range(1, len(sequences) + 1)):
            raise ExecutionStoreError("Snapshot event sequence is not contiguous.")
        if not sequences or snapshot.events[0].event_type != "created":
            raise ExecutionStoreError("Snapshot must begin with a created event.")

    def create(
        self,
        snapshot: ExecutionSnapshot,
        *,
        plan_hash: str,
        plan_version: int = 1,
        idempotency_key: str | None = None,
    ) -> ExecutionSnapshot:
        """Create an execution once, or return the prior result for a matching key."""
        self._validate_metadata(plan_hash, plan_version)
        self._validate_events(snapshot)
        if idempotency_key is not None and (
            not idempotency_key.strip() or len(idempotency_key) > 256
        ):
            raise ValueError("idempotency_key must contain 1 to 256 characters.")
        now = datetime.now(timezone.utc).isoformat()
        snapshot_json = self._json(snapshot)
        with self._connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            if idempotency_key is not None:
                existing = connection.execute(
                    "SELECT * FROM executions WHERE idempotency_key = ?",
                    (idempotency_key,),
                ).fetchone()
                if existing is not None:
                    if (
                        existing["plan_hash"] != plan_hash
                        or existing["plan_version"] != plan_version
                    ):
                        raise ExecutionStoreError(
                            "Idempotency key was already used for a different plan."
                        )
                    return ExecutionSnapshot.model_validate_json(
                        existing["snapshot_json"]
                    )
            try:
                connection.execute(
                    """
                    INSERT INTO executions(
                        execution_id, idempotency_key, plan_hash, plan_version,
                        status, snapshot_json, revision, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, 1, ?)
                    """,
                    (
                        snapshot.execution_id, idempotency_key, plan_hash,
                        plan_version, snapshot.status.value, snapshot_json, now,
                    ),
                )
            except sqlite3.IntegrityError as exc:
                raise ExecutionStoreError(
                    "Execution ID or idempotency key already exists."
                ) from exc
            connection.executemany(
                """
                INSERT INTO execution_events(
                    execution_id, sequence, event_type, event_json
                ) VALUES (?, ?, ?, ?)
                """,
                [
                    (
                        snapshot.execution_id, event.sequence, event.event_type,
                        self._json(event),
                    )
                    for event in snapshot.events
                ],
            )
        return snapshot

    def append(
        self,
        snapshot: ExecutionSnapshot,
        *,
        plan_hash: str,
        plan_version: int = 1,
    ) -> ExecutionSnapshot:
        """Atomically append only new events and update the current projection."""
        self._validate_metadata(plan_hash, plan_version)
        self._validate_events(snapshot)
        now = datetime.now(timezone.utc).isoformat()
        with self._connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute(
                "SELECT * FROM executions WHERE execution_id = ?",
                (snapshot.execution_id,),
            ).fetchone()
            if row is None:
                raise ExecutionStoreError("Execution does not exist.")
            if (
                row["plan_hash"] != plan_hash
                or row["plan_version"] != plan_version
            ):
                raise ExecutionStoreError("Execution plan identity mismatch.")
            stored = connection.execute(
                """
                SELECT sequence, event_json FROM execution_events
                WHERE execution_id = ? ORDER BY sequence
                """,
                (snapshot.execution_id,),
            ).fetchall()
            if len(snapshot.events) < len(stored):
                raise ExecutionStoreError("Snapshot cannot remove persisted events.")
            for old, new in zip(stored, snapshot.events, strict=False):
                if (
                    old["sequence"] != new.sequence
                    or old["event_json"] != self._json(new)
                ):
                    raise ExecutionStoreError(
                        "Snapshot attempts to rewrite an event."
                    )
            new_events = snapshot.events[len(stored):]
            expected = len(stored) + 1
            if new_events and new_events[0].sequence != expected:
                raise ExecutionStoreError("New event sequence is not append-only.")
            connection.executemany(
                """
                INSERT INTO execution_events(
                    execution_id, sequence, event_type, event_json
                ) VALUES (?, ?, ?, ?)
                """,
                [
                    (
                        snapshot.execution_id, event.sequence, event.event_type,
                        self._json(event),
                    )
                    for event in new_events
                ],
            )
            if not new_events and row["snapshot_json"] != self._json(snapshot):
                raise ExecutionStoreError(
                    "Snapshot projection cannot change without a new event."
                )
            if new_events:
                connection.execute(
                    """
                    UPDATE executions
                    SET status = ?, snapshot_json = ?, revision = revision + 1,
                        updated_at = ?
                    WHERE execution_id = ?
                    """,
                    (
                        snapshot.status.value, self._json(snapshot), now,
                        snapshot.execution_id,
                    ),
                )
        return snapshot

    def get(self, execution_id: str) -> ExecutionSnapshot | None:
        """Load the latest committed snapshot for an execution."""
        with self._connection() as connection:
            row = connection.execute(
                "SELECT snapshot_json FROM executions WHERE execution_id = ?",
                (execution_id,),
            ).fetchone()
        if row is None:
            return None
        return ExecutionSnapshot.model_validate_json(row["snapshot_json"])

    def recover_interrupted(self) -> list[ExecutionSnapshot]:
        """Fail closed for RUNNING work; never replay provider calls automatically.

        AWAITING_HUMAN executions are deliberately left pending. CREATED records
        are also preserved because no provider work was observed as started.
        """
        recovered: list[ExecutionSnapshot] = []
        now = datetime.now(timezone.utc)
        with self._connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            rows = connection.execute(
                "SELECT execution_id, snapshot_json FROM executions WHERE status = ?",
                (ExecutionStatus.RUNNING.value,),
            ).fetchall()
            for row in rows:
                snapshot = ExecutionSnapshot.model_validate_json(row["snapshot_json"])
                event = ExecutionEvent(
                    sequence=len(snapshot.events) + 1,
                    event_type="failed",
                    detail=(
                        "Process restarted while execution was running; "
                        "automatic replay is disabled."
                    ),
                    timestamp=now,
                )
                updated = snapshot.model_copy(update={
                    "status": ExecutionStatus.FAILED,
                    "events": [*snapshot.events, event],
                })
                self._validate_events(updated)
                connection.execute(
                    """
                    INSERT INTO execution_events(
                        execution_id, sequence, event_type, event_json
                    ) VALUES (?, ?, ?, ?)
                    """,
                    (
                        updated.execution_id, event.sequence, event.event_type,
                        self._json(event),
                    ),
                )
                connection.execute(
                    """
                    UPDATE executions
                    SET status = ?, snapshot_json = ?, revision = revision + 1,
                        updated_at = ?
                    WHERE execution_id = ?
                    """,
                    (
                        updated.status.value, self._json(updated), now.isoformat(),
                        updated.execution_id,
                    ),
                )
                recovered.append(updated)
        return recovered
