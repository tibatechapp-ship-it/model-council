"""Project memory isolation, trust, invalidation, and checkpoint tests."""
import pytest

from model_council.engine.project_memory import ProjectMemoryStore


@pytest.fixture
def memory(tmp_path):
    return ProjectMemoryStore(tmp_path / "memory.sqlite3")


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
        assert db.execute("PRAGMA user_version").fetchone()[0] == 1


def test_database_symlink_is_rejected(tmp_path):
    import os

    target = tmp_path / "target.sqlite3"
    ProjectMemoryStore(target)
    link = tmp_path / "linked.sqlite3"
    try:
        os.symlink(target, link)
    except (OSError, NotImplementedError):
        pytest.skip("Symlinks are unavailable on this platform.")
    with pytest.raises(ValueError, match="must not be a symlink"):
        ProjectMemoryStore(link)


def test_invalidated_memory_can_be_revalidated_with_same_provenance(memory):
    kwargs = {
        "project_id": "alpha",
        "content": "The API uses PostgreSQL transactions.",
        "source_ref": "architecture.md",
        "source_version": "commit-a",
        "trust_level": "verified",
        "invalidation_keys": ("api-schema",),
    }
    memory_id = memory.remember(**kwargs)
    assert memory.invalidate(
        project_id="alpha", invalidation_key="api-schema"
    ) == 1
    assert memory.search(project_id="alpha", query="PostgreSQL API") == []

    revalidated_id = memory.remember(**kwargs)
    assert revalidated_id == memory_id
    assert len(memory.search(project_id="alpha", query="PostgreSQL API")) == 1
