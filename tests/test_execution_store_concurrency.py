"""Concurrency and crash-atomicity tests for the SQLite execution store."""
import concurrent.futures  # noqa: I001
import datetime
import sqlite3
from contextlib import closing
import subprocess
import sys
import threading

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


PLAN_HASH = "c" * 64


def snapshot(status: ExecutionStatus = ExecutionStatus.CREATED) -> ExecutionSnapshot:
    return ExecutionSnapshot(
        execution_id="crash-test-execution",
        status=status,
        current_phase_index=-1,
        usage=UsageRecord(),
        events=[
            ExecutionEvent(
                sequence=1,
                event_type="created",
                detail="Validated plan accepted; no provider work performed.",
                timestamp=datetime.datetime(2026, 1, 1, tzinfo=datetime.timezone.utc),
            )
        ],
        human_approval_required=False,
        human_approved=False,
    )


def started(detail: str) -> ExecutionSnapshot:
    initial = snapshot()
    event = ExecutionEvent(
        sequence=2,
        event_type="started",
        detail=detail,
        timestamp=datetime.datetime(2026, 1, 1, tzinfo=datetime.timezone.utc),
    )
    return initial.model_copy(update={
        "status": ExecutionStatus.RUNNING,
        "events": [*initial.events, event],
    })


def test_concurrent_identical_append_is_idempotent(tmp_path):
    path = tmp_path / "concurrent-identical.sqlite3"
    first_store = SQLiteExecutionStore(path)
    second_store = SQLiteExecutionStore(path)
    initial = snapshot()
    first_store.create(initial, plan_hash=PLAN_HASH)
    candidate = started("Provider work started.")
    barrier = threading.Barrier(2)

    def append(store):
        barrier.wait(timeout=5)
        return store.append(candidate, plan_hash=PLAN_HASH)

    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(append, [first_store, second_store]))

    assert results == [candidate, candidate]
    restored = first_store.get(candidate.execution_id)
    assert restored == candidate
    assert len(restored.events) == 2


def test_concurrent_conflicting_append_cannot_overwrite_winner(tmp_path):
    path = tmp_path / "concurrent-conflict.sqlite3"
    stores = [SQLiteExecutionStore(path), SQLiteExecutionStore(path)]
    initial = snapshot()
    stores[0].create(initial, plan_hash=PLAN_HASH)
    candidates = [
        started("Writer A observed transition."),
        started("Writer B observed transition."),
    ]
    barrier = threading.Barrier(2)

    def append(item):
        index, candidate = item
        barrier.wait(timeout=5)
        try:
            stores[index].append(candidate, plan_hash=PLAN_HASH)
            return "committed"
        except ExecutionStoreError:
            return "rejected"

    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(append, enumerate(candidates)))

    assert sorted(outcomes) == ["committed", "rejected"]
    restored = stores[0].get(initial.execution_id)
    assert len(restored.events) == 2
    assert restored.events[-1].detail in {
        "Writer A observed transition.",
        "Writer B observed transition.",
    }


def test_process_crash_before_commit_rolls_back_entire_write(tmp_path):
    path = tmp_path / "crash-atomic.sqlite3"
    store = SQLiteExecutionStore(path)
    initial = snapshot()
    store.create(initial, plan_hash=PLAN_HASH)

    script = """
import os
import sqlite3
import sys

connection = sqlite3.connect(sys.argv[1], isolation_level=None)
connection.execute("BEGIN IMMEDIATE")
connection.execute(
    "UPDATE executions SET status = ?, snapshot_json = ? "
    "WHERE execution_id = ?",
    ("running", "uncommitted", "crash-test-execution"),
)
os._exit(23)
"""
    process = subprocess.run(
        [sys.executable, "-c", script, str(path)],
        check=False,
        capture_output=True,
        text=True,
        timeout=10,
    )

    assert process.returncode == 23
    restored = SQLiteExecutionStore(path).get(initial.execution_id)
    assert restored == initial
    with closing(sqlite3.connect(path)) as connection, connection:
        row = connection.execute(
            "SELECT status FROM executions WHERE execution_id = ?",
            (initial.execution_id,),
        ).fetchone()
    assert row == (ExecutionStatus.CREATED.value,)


def test_recovery_is_idempotent_across_repeated_process_starts(tmp_path):
    path = tmp_path / "recovery-restart.sqlite3"
    store = SQLiteExecutionStore(path)
    running = started("Provider work started.")
    store.create(running, plan_hash=PLAN_HASH)

    first_recovery = SQLiteExecutionStore(path).recover_interrupted()
    second_recovery = SQLiteExecutionStore(path).recover_interrupted()

    assert len(first_recovery) == 1
    assert second_recovery == []
    restored = SQLiteExecutionStore(path).get(running.execution_id)
    assert restored.status is ExecutionStatus.FAILED
    assert [event.sequence for event in restored.events] == [1, 2, 3]
    assert restored.events[-1].event_type == "failed"
