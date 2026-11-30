"""Tests for provider-backed specialist coordination."""
from model_council.engine.intelligence import ExpertRole, TaskDomain, TaskSpec
from model_council.engine.project_memory import ProjectMemoryStore
from model_council.engine.specialist_runtime import SpecialistRuntime
from model_council.providers.base import CompletionRequest, ModelProvider, TaskKind


class FakeProvider(ModelProvider):
    name = "fake"
    label = "Fake test provider"
    env_var = None
    default_model = "unit"
    offline = True
    calls = []

    def complete(self, request: CompletionRequest) -> str:
        self.calls.append(request)
        assert request.task == TaskKind.INTELLIGENCE
        return "Candidate analysis with assumptions, limitations, and testable claims."


class FakeRegistry:
    def get(self, name, **kwargs):
        assert name == "fake"
        return FakeProvider(model=kwargs.get("model"), timeout=kwargs.get("timeout"))


def _math_assignments():
    roles = (
        ExpertRole.PROBLEM_DECOMPOSER,
        ExpertRole.MATHEMATICS_EXPERT,
        ExpertRole.FORMAL_VERIFIER,
        ExpertRole.INDEPENDENT_REVIEWER,
    )
    return {role.value: "fake:unit" for role in roles}


def test_specialist_runtime_calls_roles_and_persists_trace(tmp_path):
    FakeProvider.calls = []
    memory = ProjectMemoryStore(tmp_path / "runtime.sqlite3")
    memory.remember(
        project_id="repo-a",
        content=(
            "Matrix conditioning numerical algorithms require Python 3.10 "
            "compatibility."
        ),
        source_ref="pyproject.toml",
        source_version="commit-123",
        trust_level="verified",
    )
    task = TaskSpec(
        objective=(
            "Design and verify a robust numerical algorithm for matrix conditioning."
        ),
        domain=TaskDomain.MATHEMATICS,
    )
    runtime = SpecialistRuntime(memory=memory, registry=FakeRegistry())
    result = runtime.run(
        project_id="repo-a", task=task, provider_specs=_math_assignments()
    )
    assert result.status == "needs_review"
    assert len(result.specialists) == 4
    assert all(item.status == "completed" for item in result.specialists)
    assert len(FakeProvider.calls) == 4
    assert result.memory_refs
    assert result.independence_warnings
    reviewer_call = FakeProvider.calls[-1]
    assert "OTHER SPECIALIST OUTPUTS" in reviewer_call.user
    assert result.human_gate_required is False
    stored = memory.get_task(task_id=result.task_id, project_id="repo-a")
    assert stored["state"] == "needs_review"
    assert {item["stage"] for item in stored["checkpoints"]} == {
        "routing", "memory_retrieval", "specialist_execution"
    }


def test_specialist_runtime_rejects_missing_role_assignment(tmp_path):
    runtime = SpecialistRuntime(
        memory=ProjectMemoryStore(tmp_path / "runtime.sqlite3"),
        registry=FakeRegistry(),
    )
    task = TaskSpec(
        objective="Analyze an optimization problem with constraints.",
        domain=TaskDomain.MATHEMATICS,
    )
    try:
        runtime.run(project_id="repo-a", task=task, provider_specs={})
    except ValueError as exc:
        assert "Missing provider assignments" in str(exc)
    else:
        raise AssertionError("Missing provider assignments were accepted.")


def test_runtime_does_not_promote_model_outputs_to_trusted_memory(tmp_path):
    memory = ProjectMemoryStore(tmp_path / "runtime.sqlite3")
    runtime = SpecialistRuntime(memory=memory, registry=FakeRegistry())
    task = TaskSpec(
        objective="Analyze an optimization problem with constraints.",
        domain=TaskDomain.MATHEMATICS,
    )
    result = runtime.run(
        project_id="repo-a", task=task,
        provider_specs=_math_assignments(),
    )
    assert memory.search(
        project_id="repo-a", query="Candidate analysis"
    ) == []
    assert memory.get_task(task_id=result.task_id, project_id="repo-a") is not None


def test_specialist_runtime_rejects_malformed_provider_spec_before_task_creation(tmp_path):
    memory = ProjectMemoryStore(tmp_path / "runtime.sqlite3")
    runtime = SpecialistRuntime(memory=memory, registry=FakeRegistry())
    task = TaskSpec(
        objective="Analyze an optimization problem with constraints.",
        domain=TaskDomain.MATHEMATICS,
    )
    assignments = _math_assignments()
    assignments["mathematics_expert"] = " : "
    try:
        runtime.run(project_id="repo-a", task=task, provider_specs=assignments)
    except ValueError as exc:
        assert "Invalid member spec" in str(exc)
    else:
        raise AssertionError("Malformed provider spec was accepted.")
    assert memory.search(project_id="repo-a", query="optimization") == []
