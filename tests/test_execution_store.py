"""Durable SQLite execution-store regression tests."""
import os
import sqlite3
import stat
from contextlib import closing
from datetime import datetime, timezone

import pytest

from model_council.engine.execution import (
    ExecutionEvent,
    ExecutionSnapshot,
    ExecutionStatus,
    UsageRecord,
)
from model_council.engine.execution_store import (
    ExecutionStoreError,
    SQLiteExecutionStore,
)

PLAN_HASH = "a" * 64


def make_snapshot(execution_id="execution-1", status=ExecutionStatus.CREATED):
    return ExecutionSnapshot(
        execution_id=execution_id,
        status=status,
        current_phase_index=-1,
        usage=UsageRecord(),
        events=[
            ExecutionEvent(
                sequence=1,
                event_type="created",
                detail="Validated plan accepted; no provider work performed.",
                timestamp=datetime(2026, 1, 1, tzinfo=timezone.utc),
            )
        ],
        human_approval_required=False,
        human_approved=False,
    )


def add_event(snapshot, event_type, status, detail=""):
    event = ExecutionEvent(
        sequence=len(snapshot.events) + 1,
        event_type=event_type,
        detail=detail,
        timestamp=datetime(2026, 1, 1, tzinfo=timezone.utc),
    )
    return snapshot.model_copy(update={
        "status": status,
        "events": [*snapshot.events, event],
    })



@pytest.mark.skipif(os.name != "posix", reason="POSIX permission bits required")
def test_execution_store_restricts_database_and_state_directory_permissions(tmp_path):
    path = tmp_path / "private-state" / "execution.sqlite3"
    SQLiteExecutionStore(path).create(make_snapshot(), plan_hash=PLAN_HASH)

    assert stat.S_IMODE(path.parent.stat().st_mode) == 0o700
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    for suffix in ("-wal", "-shm"):
        sidecar = path.with_name(path.name + suffix)
        if sidecar.exists():
            assert stat.S_IMODE(sidecar.stat().st_mode) == 0o600



@pytest.mark.skipif(os.name != "posix", reason="POSIX permission bits required")
def test_execution_store_refuses_shared_parent_without_changing_it(tmp_path):
    shared = tmp_path / "shared"
    shared.mkdir()
    shared.chmod(0o755)
    with pytest.raises(ExecutionStoreError, match="private"):
        SQLiteExecutionStore(shared / "execution.sqlite3")
    assert stat.S_IMODE(shared.stat().st_mode) == 0o755


def test_create_and_reload_survives_store_reopen(tmp_path):
    path = tmp_path / "execution.sqlite3"
    original = make_snapshot()
    SQLiteExecutionStore(path).create(
        original, plan_hash=PLAN_HASH, idempotency_key="request-1"
    )

    restored = SQLiteExecutionStore(path).get("execution-1")

    assert restored == original


def test_idempotency_key_returns_existing_execution(tmp_path):
    store = SQLiteExecutionStore(tmp_path / "execution.sqlite3")
    original = make_snapshot()
    store.create(original, plan_hash=PLAN_HASH, idempotency_key="request-1")

    duplicate = make_snapshot(execution_id="different-id")
    result = store.create(
        duplicate, plan_hash=PLAN_HASH, idempotency_key="request-1"
    )

    assert result.execution_id == "execution-1"


def test_idempotency_key_rejects_different_plan(tmp_path):
    store = SQLiteExecutionStore(tmp_path / "execution.sqlite3")
    store.create(make_snapshot(), plan_hash=PLAN_HASH, idempotency_key="request-1")

    with pytest.raises(ExecutionStoreError, match="different plan"):
        store.create(
            make_snapshot(execution_id="second"),
            plan_hash="b" * 64,
            idempotency_key="request-1",
        )


def test_append_is_atomic_and_preserves_event_history(tmp_path):
    store = SQLiteExecutionStore(tmp_path / "execution.sqlite3")
    created = make_snapshot()
    store.create(created, plan_hash=PLAN_HASH)
    running = add_event(created, "started", ExecutionStatus.RUNNING)

    store.append(running, plan_hash=PLAN_HASH)

    restored = store.get("execution-1")
    assert restored.status is ExecutionStatus.RUNNING
    assert [event.sequence for event in restored.events] == [1, 2]


def test_append_rejects_rewriting_existing_event(tmp_path):
    store = SQLiteExecutionStore(tmp_path / "execution.sqlite3")
    created = make_snapshot()
    store.create(created, plan_hash=PLAN_HASH)
    changed = created.model_copy(update={
        "events": [
            created.events[0].model_copy(update={"detail": "rewritten"})
        ]
    })

    with pytest.raises(ExecutionStoreError, match="rewrite"):
        store.append(changed, plan_hash=PLAN_HASH)


def test_append_rejects_plan_identity_mismatch(tmp_path):
    store = SQLiteExecutionStore(tmp_path / "execution.sqlite3")
    created = make_snapshot()
    store.create(created, plan_hash=PLAN_HASH)

    with pytest.raises(ExecutionStoreError, match="identity mismatch"):
        store.append(created, plan_hash="b" * 64)


def test_recovery_marks_running_failed_without_replaying(tmp_path):
    path = tmp_path / "execution.sqlite3"
    store = SQLiteExecutionStore(path)
    created = make_snapshot()
    store.create(created, plan_hash=PLAN_HASH)
    running = add_event(created, "started", ExecutionStatus.RUNNING)
    store.append(running, plan_hash=PLAN_HASH)

    recovered = SQLiteExecutionStore(path).recover_interrupted()

    assert len(recovered) == 1
    assert recovered[0].status is ExecutionStatus.FAILED
    assert recovered[0].events[-1].event_type == "failed"
    assert "automatic replay is disabled" in recovered[0].events[-1].detail
    assert SQLiteExecutionStore(path).get("execution-1") == recovered[0]


def test_recovery_leaves_human_decision_pending(tmp_path):
    store = SQLiteExecutionStore(tmp_path / "execution.sqlite3")
    pending = make_snapshot(status=ExecutionStatus.AWAITING_HUMAN)
    store.create(pending, plan_hash=PLAN_HASH)

    assert store.recover_interrupted() == []
    assert store.get("execution-1").status is ExecutionStatus.AWAITING_HUMAN


def test_non_file_database_is_rejected():
    with pytest.raises(ValueError, match="durable file path"):
        SQLiteExecutionStore(":memory:")


def test_unknown_schema_version_is_rejected(tmp_path):
    path = tmp_path / "future-schema.sqlite3"
    with closing(sqlite3.connect(path)) as connection, connection:
        connection.execute(
            "CREATE TABLE schema_info ("
            "singleton INTEGER PRIMARY KEY, "
            "schema_version INTEGER NOT NULL)"
        )
        connection.execute(
            "INSERT INTO schema_info(singleton, schema_version) "
            "VALUES (1, 999)"
        )

    with pytest.raises(ExecutionStoreError, match="Unsupported"):
        SQLiteExecutionStore(path)
    with closing(sqlite3.connect(path)) as connection, connection:
        tables = {
            row[0] for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        }
    assert tables == {"schema_info"}


def test_projection_cannot_change_without_an_event(tmp_path):
    store = SQLiteExecutionStore(tmp_path / "execution.sqlite3")
    created = make_snapshot()
    store.create(created, plan_hash=PLAN_HASH)
    tampered = created.model_copy(update={"status": ExecutionStatus.COMPLETED})

    with pytest.raises(ExecutionStoreError, match="without a new event"):
        store.append(tampered, plan_hash=PLAN_HASH)
