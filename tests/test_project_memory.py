"""Project memory isolation, trust, invalidation, and checkpoint tests."""
import os
import stat

import pytest

from model_council.engine.project_memory import ProjectMemoryStore


@pytest.fixture
def memory(tmp_path):
    return ProjectMemoryStore(tmp_path / "memory.sqlite3")



@pytest.mark.skipif(os.name != "posix", reason="POSIX permission bits required")
def test_memory_store_restricts_database_and_state_directory_permissions(tmp_path):
    path = tmp_path / "private-state" / "memory.sqlite3"
    memory = ProjectMemoryStore(path)
    memory.remember(
        project_id="private",
        content="A private memory record.",
        source_ref="private.md",
        source_version="1",
        trust_level="user_confirmed",
    )

    assert stat.S_IMODE(path.parent.stat().st_mode) == 0o700
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    for suffix in ("-wal", "-shm"):
        sidecar = type(path)(str(path) + suffix)
        if sidecar.exists():
            assert stat.S_IMODE(sidecar.stat().st_mode) == 0o600



@pytest.mark.skipif(os.name != "posix", reason="POSIX permission bits required")
def test_memory_store_refuses_shared_parent_without_changing_it(tmp_path):
    shared = tmp_path / "shared"
    shared.mkdir()
    shared.chmod(0o755)
    with pytest.raises(RuntimeError, match="private"):
        ProjectMemoryStore(shared / "memory.sqlite3")
    assert stat.S_IMODE(shared.stat().st_mode) == 0o755


def test_memory_is_project_scoped_and_untrusted_notes_are_not_default_context(memory):
    memory.remember(
        project_id="alpha", content="The API uses PostgreSQL transactions.",
        source_ref="architecture.md", source_version="v1",
        trust_level="user_confirmed",
    )
    memory.remember(
        project_id="alpha", content="Maybe migrate to a graph database.",
        source_ref="brainstorm.md", source_version="v1",
        trust_level="unverified",
    )
    assert len(memory.search(project_id="alpha", query="PostgreSQL API")) == 1
    assert memory.search(project_id="beta", query="PostgreSQL API") == []
    assert len(memory.search(
        project_id="alpha", query="graph database", trusted_only=False
    )) == 1
    assert memory.search(project_id="alpha", query="graph database") == []


def test_memory_deduplicates_same_provenance(memory):
    kwargs = {
        "project_id": "alpha",
        "content": "The service uses idempotency keys.",
        "source_ref": "design.md",
        "source_version": "commit-a",
        "trust_level": "verified",
    }
    first = memory.remember(**kwargs)
    second = memory.remember(**kwargs)
    assert first == second


def test_memory_invalidation_by_source_and_dependency_key(memory):
    memory.remember(
        project_id="alpha", content="Use Python 3.12 in CI.",
        source_ref="workflow.yml", source_version="a1",
        trust_level="verified", invalidation_keys=("ci-python",),
    )
    assert memory.invalidate(
        project_id="alpha", invalidation_key="ci-python"
    ) == 1
    assert memory.search(project_id="alpha", query="Python CI") == []


def test_task_checkpoints_are_persisted_and_project_scoped(memory):
    task_id = memory.start_task(
        project_id="alpha", objective="Refactor the storage transaction layer."
    )
    memory.checkpoint(
        task_id=task_id, project_id="alpha", stage="analysis",
        state="completed", notes={"files": ["store.py"], "finding_count": 2},
    )
    task = memory.get_task(task_id=task_id, project_id="alpha")
    assert task["state"] == "running"
    assert task["checkpoints"][0]["notes"]["finding_count"] == 2
    assert memory.get_task(task_id=task_id, project_id="beta") is None


def test_foreign_project_cannot_write_checkpoint(memory):
    task_id = memory.start_task(
        project_id="alpha", objective="Review the API contract."
    )
    with pytest.raises(ValueError, match="does not exist"):
        memory.checkpoint(
            task_id=task_id, project_id="beta", stage="review",
            state="completed", notes={},
        )


def test_task_terminal_state_is_immutable(memory):
    task_id = memory.start_task(project_id="alpha", objective="Verify retry semantics.")
    memory.finish_task(
        task_id=task_id, project_id="alpha", state="completed",
        result={"verified": False},
    )
    with pytest.raises(ValueError, match="no longer running"):
        memory.finish_task(
            task_id=task_id, project_id="alpha", state="failed", result={},
        )


def test_arabic_project_memory_is_searchable(memory):
    memory.remember(
        project_id="مشروع-ألف",
        content="قاعدة البيانات تستخدم معاملات SQLite وتحتاج إلى استعادة بعد التعطل.",
        source_ref="وثيقة-الهندسة.md",
        source_version="نسخة-١",
        trust_level="user_confirmed",
    )
    matches = memory.search(
        project_id="مشروع-ألف", query="استعادة SQLite بعد التعطل"
    )
    assert len(matches) == 1


def test_recovery_marks_interrupted_tasks_for_review_without_replay(memory):
    first = memory.start_task(
        project_id="alpha", objective="Inspect the parser failure."
    )
    second = memory.start_task(project_id="beta", objective="Review the API boundary.")
    assert memory.recover_interrupted_tasks(project_id="alpha") == 1
    assert memory.get_task(task_id=first, project_id="alpha")["state"] == "needs_review"
    assert memory.get_task(task_id=second, project_id="beta")["state"] == "running"
    result = memory.get_task(task_id=first, project_id="alpha")["result"]
    assert result["automatic_replay"] is False
    assert memory.recover_interrupted_tasks() == 1
    assert memory.get_task(task_id=second, project_id="beta")["state"] == "needs_review"


def test_memory_schema_version_is_declared(tmp_path):
    store = ProjectMemoryStore(tmp_path / "schema.sqlite3")
    with store._connect() as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 2



def test_semantic_relations_preserve_direction_and_project_isolation(memory):
    theorem = memory.remember(
        project_id="alpha",
        content="Every finite subgroup of a field's multiplicative group is cyclic.",
        source_ref="theorem.md", source_version="rev-1", trust_level="verified",
        metadata={"kind": "theorem", "domain": "algebra"},
    )
    proof = memory.remember(
        project_id="alpha", content="Proof by polynomial root bound.",
        source_ref="proof.md", source_version="rev-2", trust_level="user_confirmed",
        metadata={"kind": "proof"},
    )
    edge = memory.relate(
        project_id="alpha", source_memory_id=proof, target_memory_id=theorem,
        relation_type="supports", metadata={"method": "root-count"},
    )
    assert edge == memory.relate(
        project_id="alpha", source_memory_id=proof, target_memory_id=theorem,
        relation_type="supports", metadata={"method": "root-count"},
    )
    neighbors = memory.related_memories(
        project_id="alpha", memory_id=proof,
    )
    assert len(neighbors) == 1
    assert neighbors[0]["memory_id"] == theorem
    assert neighbors[0]["relation_type"] == "supports"
    assert neighbors[0]["direction"] == "outgoing"
    assert memory.related_memories(project_id="beta", memory_id=proof) == []


def test_semantic_relation_rejects_invalid_edges(memory):
    first = memory.remember(
        project_id="alpha", content="Hypothesis A.", source_ref="a.md",
        source_version="1", trust_level="verified",
    )
    second = memory.remember(
        project_id="beta", content="Hypothesis B.", source_ref="b.md",
        source_version="1", trust_level="verified",
    )
    with pytest.raises(ValueError, match="active in this project"):
        memory.relate(
            project_id="alpha", source_memory_id=first,
            target_memory_id=second, relation_type="supports",
        )
    with pytest.raises(ValueError, match="Unsupported"):
        memory.relate(
            project_id="alpha", source_memory_id=first,
            target_memory_id=first, relation_type="unknown",
        )


def test_task_linked_retrieval_respects_trust_and_boosts_relevant_context(memory):
    trusted = memory.remember(
        project_id="alpha", content="Use induction to prove the recurrence.",
        source_ref="strategy.md", source_version="commit-1",
        trust_level="verified", metadata={"kind": "strategy"},
    )
    speculative = memory.remember(
        project_id="alpha", content="Maybe use a generating function.",
        source_ref="notes.md", source_version="commit-2",
        trust_level="unverified", metadata={"kind": "hypothesis"},
    )
    task_id = memory.start_task(
        project_id="alpha", objective="Prove a recurrence relation."
    )
    memory.attach_memory_to_task(
        project_id="alpha", task_id=task_id, memory_id=trusted,
        relation_type="strategy",
    )
    memory.attach_memory_to_task(
        project_id="alpha", task_id=task_id, memory_id=speculative,
        relation_type="hypothesis",
    )
    context = memory.get_task_context(
        project_id="alpha", task_id=task_id,
    )
    assert [item["memory_id"] for item in context] == [trusted]
    all_context = memory.get_task_context(
        project_id="alpha", task_id=task_id, trusted_only=False,
    )
    assert {item["memory_id"] for item in all_context} == {trusted, speculative}
    results = memory.search(
        project_id="alpha", query="generating function recurrence",
        task_id=task_id, trusted_only=False,
    )
    assert results[0]["task_relation"] in {"strategy", "hypothesis"}
    assert "matched_terms" in results[0]


def test_task_memory_links_are_project_scoped(memory):
    memory_id = memory.remember(
        project_id="alpha", content="A verified lemma.", source_ref="lemma.md",
        source_version="1", trust_level="verified",
    )
    task_id = memory.start_task(project_id="alpha", objective="Use the lemma.")
    with pytest.raises(ValueError, match="belong to this project"):
        memory.attach_memory_to_task(
            project_id="beta", task_id=task_id, memory_id=memory_id,
        )


def test_schema_v1_database_migrates_without_losing_memory(tmp_path):
    import sqlite3

    path = tmp_path / "legacy.sqlite3"
    legacy = ProjectMemoryStore(path)
    memory_id = legacy.remember(
        project_id="alpha", content="Preserve this verified fact.",
        source_ref="legacy.md", source_version="v1", trust_level="verified",
    )
    db = sqlite3.connect(path)
    try:
        db.execute("DROP TABLE memory_relations")
        db.execute("DROP TABLE task_memory_links")
        db.execute("PRAGMA user_version = 1")
        db.commit()
    finally:
        db.close()
    migrated = ProjectMemoryStore(path)
    assert migrated.search(
        project_id="alpha", query="verified fact",
    )[0]["memory_id"] == memory_id
    with migrated._connect() as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 2
        tables = {
            row[0] for row in db.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            )
        }
    assert {"memory_relations", "task_memory_links"} <= tables



def test_invalidated_memory_nodes_are_not_graph_entry_points(memory):
    first = memory.remember(
        project_id="alpha", content="An old theorem.", source_ref="old.md",
        source_version="1", trust_level="verified",
    )
    second = memory.remember(
        project_id="alpha", content="A supporting proof.", source_ref="proof.md",
        source_version="1", trust_level="verified",
    )
    memory.relate(
        project_id="alpha", source_memory_id=second,
        target_memory_id=first, relation_type="supports",
    )
    assert memory.invalidate(project_id="alpha", source_ref="old.md") == 1
    assert memory.related_memories(
        project_id="alpha", memory_id=first,
    ) == []
    assert memory.related_memories(
        project_id="alpha", memory_id=second,
    ) == []
