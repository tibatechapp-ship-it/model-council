"""Tests for provider-backed specialist coordination."""
from model_council.engine.intelligence import ExpertRole, TaskDomain, TaskSpec
from model_council.engine.project_memory import ProjectMemoryStore
from model_council.engine.specialist_runtime import (
    SpecialistRuntime,
    SymbolicMathRequest,
)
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


def test_runtime_rejects_malformed_provider_spec_before_task_creation(tmp_path):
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


def test_runtime_executes_explicit_symbolic_request_and_supplies_evidence(tmp_path):
    FakeProvider.calls = []
    memory = ProjectMemoryStore(tmp_path / "runtime.sqlite3")
    runtime = SpecialistRuntime(memory=memory, registry=FakeRegistry())
    task = TaskSpec(
        objective="Simplify the rational expression and review the result.",
        domain=TaskDomain.MATHEMATICS,
    )
    request = SymbolicMathRequest(
        operation="simplify",
        expressions=("(x**2 - 1) / (x - 1)",),
        symbols=("x",),
    )
    result = runtime.run(
        project_id="math-project",
        task=task,
        provider_specs=_math_assignments(),
        math_requests=(request,),
    )
    assert result.tool_observations[0].status == "completed"
    assert result.tool_observations[0].output == "x + 1"
    observation = result.tool_observations[0]
    assert observation.assurance == "symbolic_computation_not_formal_proof"
    assert observation.tool_name == "sympy"
    assert observation.tool_version
    assert observation.input_sha256
    assert observation.output_sha256
    assert '"expressions":["(x**2 - 1) / (x - 1)"]' in observation.request_json
    assert all(
        "DETERMINISTIC TOOL OBSERVATIONS" in call.user
        and "x + 1" in call.user
        for call in FakeProvider.calls
    )
    stored = memory.get_task(task_id=result.task_id, project_id="math-project")
    persisted = stored["result"]["tool_observations"][0]
    assert persisted["input_sha256"] == observation.input_sha256
    assert persisted["output_sha256"] == observation.output_sha256
    assert "tool_execution" in {
        checkpoint["stage"] for checkpoint in stored["checkpoints"]
    }


def test_failed_symbolic_request_forces_review_and_is_not_hidden(tmp_path):
    memory = ProjectMemoryStore(tmp_path / "runtime.sqlite3")
    runtime = SpecialistRuntime(memory=memory, registry=FakeRegistry())
    task = TaskSpec(
        objective="Review an unsafe symbolic expression.",
        domain=TaskDomain.MATHEMATICS,
    )
    request = SymbolicMathRequest(
        operation="simplify",
        expressions=("__import__('os')",),
    )
    result = runtime.run(
        project_id="math-project",
        task=task,
        provider_specs=_math_assignments(),
        math_requests=(request,),
    )
    assert result.tool_observations[0].status == "failed"
    assert result.tool_observations[0].error_type == "SymbolicMathError"
    assert result.tool_observations[0].input_sha256
    assert result.tool_observations[0].output_sha256
    assert result.status == "needs_review"


def test_symbolic_request_contract_rejects_invalid_operation_shape():
    try:
        SymbolicMathRequest(
            operation="verify_identity",
            expressions=("x",),
            symbols=("x",),
        )
    except ValueError as exc:
        assert "exactly 2" in str(exc)
    else:
        raise AssertionError("Invalid identity request was accepted.")


def test_runtime_bounds_symbolic_tool_request_batch(tmp_path):
    runtime = SpecialistRuntime(
        memory=ProjectMemoryStore(tmp_path / "runtime.sqlite3"),
        registry=FakeRegistry(),
    )
    task = TaskSpec(
        objective="Simplify a collection of expressions.",
        domain=TaskDomain.MATHEMATICS,
    )
    request = SymbolicMathRequest(
        operation="simplify", expressions=("x + 1",), symbols=("x",)
    )
    try:
        runtime.run(
            project_id="math-project",
            task=task,
            provider_specs=_math_assignments(),
            math_requests=(request,) * 9,
        )
    except ValueError as exc:
        assert "At most 8" in str(exc)
    else:
        raise AssertionError("Oversized math request batch was accepted.")


def test_tool_observation_rejects_tampered_output_provenance(tmp_path):
    from hashlib import sha256

    from model_council.engine.specialist_runtime import ToolObservation

    request_json = '{"expressions":["x + 1"],"operation":"simplify"}'
    output = "x + 1"
    observation = ToolObservation(
        operation="simplify",
        status="completed",
        tool_version="1.0",
        request_json=request_json,
        input_sha256=sha256(request_json.encode()).hexdigest(),
        output=output,
        output_sha256=sha256(output.encode()).hexdigest(),
    )
    assert observation.output == output
    payload = observation.model_dump()
    payload["output"] = "tampered"
    try:
        ToolObservation(**payload)
    except ValueError as exc:
        assert "output_sha256 does not match output" in str(exc)
    else:
        raise AssertionError("Tampered tool output was accepted.")



def test_symbolic_request_rejects_nonfinite_or_boolean_substitutions():
    for value in (float("nan"), float("inf"), float("-inf"), True):
        try:
            SymbolicMathRequest(
                operation="evaluate",
                expressions=("x",),
                symbols=("x",),
                substitutions={"x": value},
            )
        except ValueError:
            continue
        raise AssertionError(f"Invalid substitution was accepted: {value!r}")


def test_tool_observation_rejects_nonstandard_json_constants():
    from hashlib import sha256

    from model_council.engine.specialist_runtime import ToolObservation

    request_json = '{"expressions":["x"],"operation":"simplify","value":NaN}'
    try:
        ToolObservation(
            operation="simplify",
            status="completed",
            tool_version="1.0",
            request_json=request_json,
            input_sha256=sha256(request_json.encode()).hexdigest(),
            output="x",
            output_sha256=sha256(b"x").hexdigest(),
        )
    except ValueError as exc:
        assert "strict JSON" in str(exc)
    else:
        raise AssertionError("Non-standard JSON constant was accepted.")

def test_tool_observation_rejects_noncanonical_request_json():
    from hashlib import sha256

    from model_council.engine.specialist_runtime import ToolObservation

    request_json = '{"operation": "simplify", "expressions": ["x"]}'
    try:
        ToolObservation(
            operation="simplify",
            status="completed",
            tool_version="1.0",
            request_json=request_json,
            input_sha256=sha256(request_json.encode()).hexdigest(),
            output="x",
            output_sha256=sha256(b"x").hexdigest(),
        )
    except ValueError as exc:
        assert "canonical JSON" in str(exc)
    else:
        raise AssertionError("Noncanonical request JSON was accepted.")
