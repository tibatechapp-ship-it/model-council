"""Project-scoped durable memory and task checkpoints.

Memory is explicit: model outputs are not silently promoted into trusted facts.
Only user_confirmed/verified records are returned by trusted retrieval.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import stat
import time
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Any

_TRUSTED_LEVELS = {"user_confirmed", "verified"}
_RELATION_TYPES = {
    "supports", "contradicts", "derived_from", "tests", "refines",
    "applies_to", "refutes", "explains",
}
_TASK_RELATION_TYPES = {
    "context", "hypothesis", "evidence", "strategy", "failure", "result",
}
_TOKEN_RE = re.compile(r"[\w]{2,}", re.UNICODE)


class ProjectMemoryStore:
    """SQLite memory isolated by project_id with provenance and invalidation."""

    def __init__(self, database: str | Path, *, timeout: float = 5.0) -> None:
        database_path = Path(database).expanduser()
        self.database = str(database_path)
        self.timeout = timeout
        database_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        if os.name == "posix":
            if database_path.parent.is_symlink():
                raise RuntimeError("Project-memory state directory must not be a symlink.")
            if database_path.is_symlink():
                raise RuntimeError("Project-memory database must not be a symlink.")
            try:
                parent_mode = stat.S_IMODE(database_path.parent.stat().st_mode)
                if parent_mode & 0o077 or parent_mode & 0o700 != 0o700:
                    raise PermissionError(
                        "Project-memory state directory must already be private (0700)."
                    )
                if database_path.exists():
                    database_path.chmod(0o600)
            except OSError as exc:
                raise RuntimeError(
                    "Project-memory database and parent directory must remain private."
                ) from exc
        self._initialize()
        if os.name == "posix":
            try:
                database_path.chmod(0o600)
                for suffix in ("-wal", "-shm"):
                    sidecar = Path(str(database_path) + suffix)
                    if sidecar.exists():
                        sidecar.chmod(0o600)
            except OSError as exc:
                raise RuntimeError(
                    "Project-memory database and parent directory must remain private."
                ) from exc

    @contextmanager
    def _connect(self):
        connection = sqlite3.connect(
            self.database, timeout=self.timeout, isolation_level=None
        )
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA busy_timeout = 5000")
        try:
            yield connection
        finally:
            connection.close()

    def _initialize(self) -> None:
        with self._connect() as db:
            db.execute("PRAGMA journal_mode = WAL")
            schema_version = db.execute("PRAGMA user_version").fetchone()[0]
            if schema_version > 2:
                raise RuntimeError(
                    f"Unsupported project-memory schema version: {schema_version}"
                )
            db.executescript(
                """
                CREATE TABLE IF NOT EXISTS project_memory (
                    memory_id TEXT PRIMARY KEY,
                    project_id TEXT NOT NULL,
                    content TEXT NOT NULL,
                    content_hash TEXT NOT NULL,
                    source_ref TEXT NOT NULL,
                    source_version TEXT NOT NULL,
                    trust_level TEXT NOT NULL,
                    invalidation_keys TEXT NOT NULL,
                    metadata_json TEXT NOT NULL,
                    created_at REAL NOT NULL,
                    invalidated_at REAL,
                    UNIQUE(project_id, content_hash, source_ref, source_version)
                );
                CREATE INDEX IF NOT EXISTS idx_memory_project_active
                    ON project_memory(project_id, invalidated_at, trust_level);
                CREATE TABLE IF NOT EXISTS task_runs (
                    task_id TEXT PRIMARY KEY,
                    project_id TEXT NOT NULL,
                    objective TEXT NOT NULL,
                    state TEXT NOT NULL,
                    result_json TEXT,
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_task_project
                    ON task_runs(project_id, created_at);
                CREATE TABLE IF NOT EXISTS task_checkpoints (
                    checkpoint_id TEXT PRIMARY KEY,
                    task_id TEXT NOT NULL REFERENCES task_runs(task_id),
                    project_id TEXT NOT NULL,
                    stage TEXT NOT NULL,
                    state TEXT NOT NULL,
                    notes_json TEXT NOT NULL,
                    created_at REAL NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_checkpoint_task
                    ON task_checkpoints(task_id, created_at);
                CREATE TABLE IF NOT EXISTS memory_relations (
                    relation_id TEXT PRIMARY KEY,
                    project_id TEXT NOT NULL,
                    source_memory_id TEXT NOT NULL REFERENCES project_memory(memory_id),
                    target_memory_id TEXT NOT NULL REFERENCES project_memory(memory_id),
                    relation_type TEXT NOT NULL,
                    metadata_json TEXT NOT NULL,
                    created_at REAL NOT NULL,
                    UNIQUE(
                        project_id, source_memory_id, target_memory_id, relation_type
                    ),
                    CHECK(source_memory_id != target_memory_id)
                );
                CREATE INDEX IF NOT EXISTS idx_memory_relations_source
                    ON memory_relations(project_id, source_memory_id, relation_type);
                CREATE INDEX IF NOT EXISTS idx_memory_relations_target
                    ON memory_relations(project_id, target_memory_id, relation_type);
                CREATE TABLE IF NOT EXISTS task_memory_links (
                    project_id TEXT NOT NULL,
                    task_id TEXT NOT NULL REFERENCES task_runs(task_id),
                    memory_id TEXT NOT NULL REFERENCES project_memory(memory_id),
                    relation_type TEXT NOT NULL,
                    created_at REAL NOT NULL,
                    PRIMARY KEY(project_id, task_id, memory_id, relation_type)
                );
                CREATE INDEX IF NOT EXISTS idx_task_memory_links_task
                    ON task_memory_links(project_id, task_id, relation_type);
                """
            )
            db.execute("PRAGMA user_version = 2")

    @staticmethod
    def _project(project_id: str) -> str:
        value = project_id.strip()
        if not value or len(value) > 200:
            raise ValueError("project_id must contain 1..200 characters.")
        return value

    def remember(
        self,
        *,
        project_id: str,
        content: str,
        source_ref: str,
        source_version: str,
        trust_level: str = "unverified",
        invalidation_keys: tuple[str, ...] = (),
        metadata: dict[str, Any] | None = None,
    ) -> str:
        project = self._project(project_id)
        if not content.strip() or len(content) > 20000:
            raise ValueError("Memory content must contain 1..20000 characters.")
        if not source_ref.strip() or not source_version.strip():
            raise ValueError("Memory requires source_ref and source_version.")
        if trust_level not in {"unverified", *_TRUSTED_LEVELS}:
            raise ValueError("Unsupported memory trust_level.")
        if len(invalidation_keys) > 100:
            raise ValueError("At most 100 invalidation keys are allowed.")
        digest = hashlib.sha256(content.strip().encode("utf-8")).hexdigest()
        memory_id = uuid.uuid4().hex
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            existing = db.execute(
                """SELECT memory_id FROM project_memory
                   WHERE project_id=? AND content_hash=? AND source_ref=?
                     AND source_version=? AND invalidated_at IS NULL""",
                (project, digest, source_ref, source_version),
            ).fetchone()
            if existing:
                db.execute("COMMIT")
                return str(existing["memory_id"])
            db.execute(
                """INSERT INTO project_memory
                   (memory_id, project_id, content, content_hash, source_ref,
                    source_version, trust_level, invalidation_keys,
                    metadata_json, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    memory_id, project, content.strip(), digest, source_ref,
                    source_version, trust_level,
                    json.dumps(sorted(set(invalidation_keys))),
                    json.dumps(metadata or {}, ensure_ascii=False, sort_keys=True),
                    time.time(),
                ),
            )
            db.execute("COMMIT")
        return memory_id

    def search(
        self,
        *,
        project_id: str,
        query: str,
        limit: int = 8,
        trusted_only: bool = True,
        task_id: str | None = None,
    ) -> list[dict[str, Any]]:
        """Rank project memories across content, provenance, and metadata.

        Scores are deterministic retrieval heuristics, not probabilities or
        claims that a retrieved record is true. Task-linked records receive a
        small contextual boost, while trust filtering remains mandatory.
        """
        project = self._project(project_id)
        if not 1 <= limit <= 50:
            raise ValueError("limit must be between 1 and 50.")
        terms = {token.casefold() for token in _TOKEN_RE.findall(query)}
        if not terms:
            return []
        with self._connect() as db:
            linked: dict[str, str] = {}
            if task_id is not None:
                task = db.execute(
                    "SELECT 1 FROM task_runs WHERE task_id=? AND project_id=?",
                    (task_id, project),
                ).fetchone()
                if task is None:
                    raise ValueError("Task does not exist in this project.")
                links = db.execute(
                    """SELECT memory_id, relation_type FROM task_memory_links
                       WHERE task_id=? AND project_id=?""",
                    (task_id, project),
                ).fetchall()
                linked = {row["memory_id"]: row["relation_type"] for row in links}
            rows = db.execute(
                """SELECT memory_id, content, source_ref, source_version,
                          trust_level, invalidation_keys, metadata_json, created_at
                   FROM project_memory
                   WHERE project_id=? AND invalidated_at IS NULL
                     AND (? = 0 OR trust_level IN ('user_confirmed', 'verified'))""",
                (project, 0 if not trusted_only else 1),
            ).fetchall()
        ranked = []
        for row in rows:
            metadata = json.loads(row["metadata_json"])
            metadata_text = json.dumps(metadata, ensure_ascii=False, sort_keys=True)
            fields = {
                "content": {
                    token.casefold() for token in _TOKEN_RE.findall(row["content"])
                },
                "metadata": {
                    token.casefold() for token in _TOKEN_RE.findall(metadata_text)
                },
                "source_ref": {
                    token.casefold() for token in _TOKEN_RE.findall(row["source_ref"])
                },
            }
            weights = {"content": 1.0, "metadata": 0.8, "source_ref": 0.45}
            matched = {name: sorted(terms & values) for name, values in fields.items()}
            score = sum(
                weights[name] * len(values) / len(terms)
                for name, values in matched.items()
            )
            if not score:
                continue
            relation = linked.get(row["memory_id"])
            if relation:
                score += 0.15
            if row["trust_level"] == "user_confirmed":
                score += 0.03
            elif row["trust_level"] == "verified":
                score += 0.05
            ranked.append((score, row, matched, relation))
        ranked.sort(key=lambda item: (item[0], item[1]["created_at"]), reverse=True)
        return [
            {
                "memory_id": row["memory_id"],
                "content": row["content"],
                "source_ref": row["source_ref"],
                "source_version": row["source_version"],
                "trust_level": row["trust_level"],
                "invalidation_keys": json.loads(row["invalidation_keys"]),
                "metadata": json.loads(row["metadata_json"]),
                "relevance": score,
                "matched_terms": matched,
                "task_relation": relation,
            }
            for score, row, matched, relation in ranked[:limit]
        ]

    def relate(
        self,
        *,
        project_id: str,
        source_memory_id: str,
        target_memory_id: str,
        relation_type: str,
        metadata: dict[str, Any] | None = None,
    ) -> str:
        """Create an explicit, project-scoped semantic edge between memories."""
        project = self._project(project_id)
        if relation_type not in _RELATION_TYPES:
            raise ValueError("Unsupported memory relation type.")
        if source_memory_id == target_memory_id:
            raise ValueError("A memory cannot be related to itself.")
        relation_id = uuid.uuid4().hex
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            ids = db.execute(
                """SELECT memory_id FROM project_memory
                   WHERE project_id=? AND invalidated_at IS NULL
                     AND memory_id IN (?, ?)""",
                (project, source_memory_id, target_memory_id),
            ).fetchall()
            if len(ids) != 2:
                raise ValueError("Both memories must be active in this project.")
            db.execute(
                """INSERT INTO memory_relations
                   (relation_id, project_id, source_memory_id, target_memory_id,
                    relation_type, metadata_json, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(
                       project_id, source_memory_id, target_memory_id, relation_type
                   )
                   DO NOTHING""",
                (relation_id, project, source_memory_id, target_memory_id,
                 relation_type,
                 json.dumps(metadata or {}, ensure_ascii=False, sort_keys=True),
                 time.time()),
            )
            existing = db.execute(
                """SELECT relation_id FROM memory_relations
                   WHERE project_id=? AND source_memory_id=? AND target_memory_id=?
                     AND relation_type=?""",
                (project, source_memory_id, target_memory_id, relation_type),
            ).fetchone()
            db.execute("COMMIT")
        return str(existing["relation_id"])

    def related_memories(
        self,
        *,
        project_id: str,
        memory_id: str,
        limit: int = 20,
        trusted_only: bool = True,
    ) -> list[dict[str, Any]]:
        """Return one-hop neighbors with edge direction and provenance."""
        project = self._project(project_id)
        if not 1 <= limit <= 100:
            raise ValueError("limit must be between 1 and 100.")
        with self._connect() as db:
            anchor = db.execute(
                """SELECT 1 FROM project_memory
                   WHERE memory_id=? AND project_id=? AND invalidated_at IS NULL""",
                (memory_id, project),
            ).fetchone()
            if anchor is None:
                return []
            rows = db.execute(
                """SELECT r.relation_type, r.metadata_json,
                          CASE WHEN r.source_memory_id=? THEN 'outgoing'
                               ELSE 'incoming' END AS direction,
                          m.memory_id, m.content, m.source_ref, m.source_version,
                          m.trust_level, m.metadata_json AS memory_metadata
                   FROM memory_relations r
                   JOIN project_memory m ON m.memory_id = CASE
                       WHEN r.source_memory_id=? THEN r.target_memory_id
                       ELSE r.source_memory_id END
                   WHERE r.project_id=?
                     AND (r.source_memory_id=? OR r.target_memory_id=?)
                     AND m.project_id=? AND m.invalidated_at IS NULL
                     AND (? = 0 OR m.trust_level IN ('user_confirmed', 'verified'))
                   ORDER BY r.created_at DESC LIMIT ?""",
                (memory_id, memory_id, project, memory_id, memory_id,
                 project, 0 if not trusted_only else 1, limit),
            ).fetchall()
        return [
            {
                "memory_id": row["memory_id"],
                "content": row["content"],
                "source_ref": row["source_ref"],
                "source_version": row["source_version"],
                "trust_level": row["trust_level"],
                "relation_type": row["relation_type"],
                "direction": row["direction"],
                "relation_metadata": json.loads(row["metadata_json"]),
                "metadata": json.loads(row["memory_metadata"]),
            }
            for row in rows
        ]

    def attach_memory_to_task(
        self,
        *,
        project_id: str,
        task_id: str,
        memory_id: str,
        relation_type: str = "context",
    ) -> None:
        """Attach a memory to a task without changing its trust level."""
        project = self._project(project_id)
        if relation_type not in _TASK_RELATION_TYPES:
            raise ValueError("Unsupported task-memory relation type.")
        with self._connect() as db:
            task = db.execute(
                "SELECT 1 FROM task_runs WHERE task_id=? AND project_id=?",
                (task_id, project),
            ).fetchone()
            memory = db.execute(
                """SELECT 1 FROM project_memory WHERE memory_id=? AND project_id=?
                   AND invalidated_at IS NULL""",
                (memory_id, project),
            ).fetchone()
            if task is None or memory is None:
                raise ValueError("Task and active memory must belong to this project.")
            db.execute(
                """INSERT INTO task_memory_links
                   (project_id, task_id, memory_id, relation_type, created_at)
                   VALUES (?, ?, ?, ?, ?)
                   ON CONFLICT(
                       project_id, task_id, memory_id, relation_type
                   ) DO NOTHING""",
                (project, task_id, memory_id, relation_type, time.time()),
            )

    def get_task_context(
        self, *, project_id: str, task_id: str, trusted_only: bool = True,
        limit: int = 30,
    ) -> list[dict[str, Any]]:
        """Read explicitly task-linked memory, keeping trust visible."""
        project = self._project(project_id)
        if not 1 <= limit <= 100:
            raise ValueError("limit must be between 1 and 100.")
        with self._connect() as db:
            task = db.execute(
                "SELECT 1 FROM task_runs WHERE task_id=? AND project_id=?",
                (task_id, project),
            ).fetchone()
            if task is None:
                raise ValueError("Task does not exist in this project.")
            rows = db.execute(
                """SELECT m.memory_id, m.content, m.source_ref, m.source_version,
                          m.trust_level, m.metadata_json, l.relation_type
                   FROM task_memory_links l
                   JOIN project_memory m ON m.memory_id=l.memory_id
                   WHERE l.project_id=? AND l.task_id=? AND m.project_id=?
                     AND m.invalidated_at IS NULL
                     AND (? = 0 OR m.trust_level IN ('user_confirmed', 'verified'))
                   ORDER BY l.created_at DESC LIMIT ?""",
                (project, task_id, project, 0 if not trusted_only else 1, limit),
            ).fetchall()
        return [
            {
                "memory_id": row["memory_id"],
                "content": row["content"],
                "source_ref": row["source_ref"],
                "source_version": row["source_version"],
                "trust_level": row["trust_level"],
                "metadata": json.loads(row["metadata_json"]),
                "task_relation": row["relation_type"],
            }
            for row in rows
        ]

    def invalidate(
        self, *, project_id: str, source_ref: str | None = None,
        invalidation_key: str | None = None,
    ) -> int:
        project = self._project(project_id)
        if bool(source_ref) == bool(invalidation_key):
            raise ValueError("Provide exactly one of source_ref or invalidation_key.")
        now = time.time()
        with self._connect() as db:
            if source_ref:
                cursor = db.execute(
                    """UPDATE project_memory SET invalidated_at=?
                       WHERE project_id=? AND source_ref=?
                         AND invalidated_at IS NULL""",
                    (now, project, source_ref),
                )
            else:
                rows = db.execute(
                    """SELECT memory_id, invalidation_keys FROM project_memory
                       WHERE project_id=? AND invalidated_at IS NULL""",
                    (project,),
                ).fetchall()
                ids = [
                    row["memory_id"] for row in rows
                    if invalidation_key in json.loads(row["invalidation_keys"])
                ]
                if not ids:
                    return 0
                placeholders = ",".join("?" for _ in ids)
                cursor = db.execute(
                    f"UPDATE project_memory SET invalidated_at=? "
                    f"WHERE memory_id IN ({placeholders})",
                    (now, *ids),
                )
            return int(cursor.rowcount)

    def start_task(self, *, project_id: str, objective: str) -> str:
        project = self._project(project_id)
        if not objective.strip():
            raise ValueError("Task objective must not be empty.")
        task_id = uuid.uuid4().hex
        now = time.time()
        with self._connect() as db:
            db.execute(
                """INSERT INTO task_runs
                   (task_id, project_id, objective, state, created_at, updated_at)
                   VALUES (?, ?, ?, 'running', ?, ?)""",
                (task_id, project, objective, now, now),
            )
        return task_id

    def checkpoint(
        self, *, task_id: str, project_id: str, stage: str, state: str,
        notes: dict[str, Any],
    ) -> str:
        project = self._project(project_id)
        if not stage.strip() or not state.strip():
            raise ValueError("Checkpoint stage and state are required.")
        checkpoint_id = uuid.uuid4().hex
        with self._connect() as db:
            exists = db.execute(
                "SELECT 1 FROM task_runs WHERE task_id=? AND project_id=?",
                (task_id, project),
            ).fetchone()
            if not exists:
                raise ValueError("Task does not exist in this project.")
            db.execute(
                """INSERT INTO task_checkpoints
                   (checkpoint_id, task_id, project_id, stage, state,
                    notes_json, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (
                    checkpoint_id, task_id, project, stage, state,
                    json.dumps(notes, ensure_ascii=False, sort_keys=True),
                    time.time(),
                ),
            )
        return checkpoint_id

    def finish_task(
        self, *, task_id: str, project_id: str, state: str,
        result: dict[str, Any],
    ) -> None:
        project = self._project(project_id)
        if state not in {"completed", "partial", "failed", "needs_review"}:
            raise ValueError("Unsupported terminal task state.")
        with self._connect() as db:
            cursor = db.execute(
                """UPDATE task_runs SET state=?, result_json=?, updated_at=?
                   WHERE task_id=? AND project_id=? AND state='running'""",
                (
                    state, json.dumps(result, ensure_ascii=False, sort_keys=True),
                    time.time(), task_id, project,
                ),
            )
            if cursor.rowcount != 1:
                raise ValueError("Task is missing, foreign, or no longer running.")


    def recover_interrupted_tasks(self, *, project_id: str | None = None) -> int:
        """Mark abandoned running tasks for review; never replay provider work."""
        if project_id is not None:
            project = self._project(project_id)
        now = time.time()
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if project_id is None:
                cursor = db.execute(
                    """UPDATE task_runs SET state='needs_review', updated_at=?,
                       result_json=? WHERE state='running'""",
                    (
                        now,
                        json.dumps(
                            {"recovery": "process_interruption",
                             "automatic_replay": False},
                            sort_keys=True,
                        ),
                    ),
                )
            else:
                cursor = db.execute(
                    """UPDATE task_runs SET state='needs_review', updated_at=?,
                       result_json=? WHERE state='running' AND project_id=?""",
                    (
                        now,
                        json.dumps(
                            {"recovery": "process_interruption",
                             "automatic_replay": False},
                            sort_keys=True,
                        ),
                        project,
                    ),
                )
            db.execute("COMMIT")
            return int(cursor.rowcount)

    def get_task(self, *, task_id: str, project_id: str) -> dict[str, Any] | None:
        project = self._project(project_id)
        with self._connect() as db:
            row = db.execute(
                """SELECT task_id, project_id, objective, state, result_json,
                          created_at, updated_at FROM task_runs
                   WHERE task_id=? AND project_id=?""",
                (task_id, project),
            ).fetchone()
            if row is None:
                return None
            checkpoints = db.execute(
                """SELECT checkpoint_id, stage, state, notes_json, created_at
                   FROM task_checkpoints WHERE task_id=? AND project_id=?
                   ORDER BY created_at""",
                (task_id, project),
            ).fetchall()
        result = dict(row)
        result["result"] = (
            json.loads(result.pop("result_json"))
            if result["result_json"] else None
        )
        result["checkpoints"] = [
            {
                "checkpoint_id": item["checkpoint_id"],
                "stage": item["stage"],
                "state": item["state"],
                "notes": json.loads(item["notes_json"]),
                "created_at": item["created_at"],
            }
            for item in checkpoints
        ]
        return result
