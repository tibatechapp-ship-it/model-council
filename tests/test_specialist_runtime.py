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



def test_confidential_specialist_task_requires_approval_before_persistence(tmp_path):
    import sqlite3

    FakeProvider.calls = []
    memory = ProjectMemoryStore(tmp_path / "runtime.sqlite3")
    runtime = SpecialistRuntime(memory=memory, registry=FakeRegistry())
    task = TaskSpec(
        objective="Review a confidential numerical algorithm and its assumptions.",
        domain=TaskDomain.MATHEMATICS,
        privacy_class="confidential",
    )
    try:
        runtime.run(
            project_id="private-repo",
            task=task,
            provider_specs=_math_assignments(),
        )
    except ValueError as exc:
        assert "before provider resolution or task persistence" in str(exc)
    else:
        raise AssertionError("Confidential task was accepted without approval.")

    with sqlite3.connect(memory.database) as db:
        assert db.execute("SELECT COUNT(*) FROM task_runs").fetchone()[0] == 0
    assert FakeProvider.calls == []


def test_restricted_specialist_task_records_approval_before_provider_calls(tmp_path):
    FakeProvider.calls = []
    memory = ProjectMemoryStore(tmp_path / "runtime.sqlite3")
    runtime = SpecialistRuntime(memory=memory, registry=FakeRegistry())
    task = TaskSpec(
        objective="Review a restricted mathematical proof obligation.",
        domain=TaskDomain.MATHEMATICS,
        privacy_class="restricted",
    )
    result = runtime.run(
        project_id="private-repo",
        task=task,
        provider_specs=_math_assignments(),
        human_privacy_approved=True,
    )

    stored = memory.get_task(task_id=result.task_id, project_id="private-repo")
    stages = [
        (item["stage"], item["state"]) for item in stored["checkpoints"]
    ]
    assert stages[0] == ("privacy_approval", "human_approved")
    assert stages[1][0] == "routing"
    assert FakeProvider.calls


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



def test_specialist_runtime_supplies_trusted_graph_counterevidence(tmp_path):
    FakeProvider.calls = []
    memory = ProjectMemoryStore(tmp_path / "runtime.sqlite3")
    anchor_id = memory.remember(
        project_id="repo-a",
        content=(
            "Verified matrix conditioning algorithm invariant strategy "
            "for numerical stability."
        ),
        source_ref="notes:matrix-invariant",
        source_version="commit-20",
        trust_level="verified",
    )
    counterexample_id = memory.remember(
        project_id="repo-a",
        content="Counterexample refutes proposed method on singular input.",
        source_ref="paper:counterexample",
        source_version="rev-2",
        trust_level="verified",
    )
    memory.relate(
        project_id="repo-a",
        source_memory_id=anchor_id,
        target_memory_id=counterexample_id,
        relation_type="refutes",
        metadata={"scope": "singular-matrices"},
    )
    memory.remember(
        project_id="repo-a",
        content="Unverified matrix conditioning algorithm invariant strategy.",
        source_ref="note:unverified",
        source_version="draft-1",
        trust_level="unverified",
    )
    memory.remember(
        project_id="repo-b",
        content="Verified matrix conditioning algorithm invariant strategy.",
        source_ref="other-project:method",
        source_version="commit-1",
        trust_level="verified",
    )
    memory.remember(
        project_id="repo-a",
        content="Old verified matrix conditioning algorithm invariant strategy.",
        source_ref="paper:obsolete",
        source_version="rev-1",
        trust_level="verified",
    )
    memory.invalidate(project_id="repo-a", source_ref="paper:obsolete")

    task = TaskSpec(
        objective="Design matrix conditioning algorithm using invariant preservation.",
        domain=TaskDomain.MATHEMATICS,
    )
    result = SpecialistRuntime(
        memory=memory, registry=FakeRegistry()
    ).run(
        project_id="repo-a",
        task=task,
        provider_specs=_math_assignments(),
    )

    assert set(result.memory_refs) == {anchor_id, counterexample_id}
    assert len(FakeProvider.calls) == 4
    for call in FakeProvider.calls:
        assert (
            "Retrieved memories and graph relations are context, not proof"
            in call.system
        )
        assert "trust=verified" in call.user
        assert "source=notes:matrix-invariant@commit-20" in call.user
        assert "source=paper:counterexample@rev-2" in call.user
        assert "refutes" in call.user
        assert "singular-matrices" in call.user
        assert "note:unverified" not in call.user
        assert "other-project:method" not in call.user
        assert "paper:obsolete" not in call.user

    stored = memory.get_task(task_id=result.task_id, project_id="repo-a")
    retrieval = next(
        item for item in stored["checkpoints"]
        if item["stage"] == "memory_retrieval"
    )
    records = {item["memory_id"]: item for item in retrieval["notes"]["records"]}
    assert set(records) == {anchor_id, counterexample_id}
    assert records[counterexample_id]["retrieval_origin"] == "graph"
    assert records[counterexample_id]["trust_level"] == "verified"
    assert (
        records[counterexample_id]["graph_relations"][0]["relation_type"]
        == "refutes"
    )
    assert records[counterexample_id]["graph_relations"][0]["direction"] == "outgoing"
    linked = memory.get_task_context(
        project_id="repo-a", task_id=result.task_id, trusted_only=True
    )
    assert {item["memory_id"] for item in linked} == {anchor_id, counterexample_id}


def test_specialist_runtime_fails_closed_when_memory_retrieval_fails(tmp_path):
    FakeProvider.calls = []
    memory = ProjectMemoryStore(tmp_path / "runtime.sqlite3")
    runtime = SpecialistRuntime(memory=memory, registry=FakeRegistry())

    def fail_search(**kwargs):
        raise RuntimeError("memory store unavailable")

    memory.search = fail_search
    task = TaskSpec(
        objective="Analyze an optimization problem with constraints.",
        domain=TaskDomain.MATHEMATICS,
    )
    try:
        runtime.run(
            project_id="repo-a",
            task=task,
            provider_specs=_math_assignments(),
        )
    except RuntimeError as exc:
        assert "unavailable" in str(exc)
    else:
        raise AssertionError("Memory retrieval failure was ignored.")

    with memory._connect() as db:
        row = db.execute(
            "SELECT state, result_json FROM task_runs WHERE project_id=?",
            ("repo-a",),
        ).fetchone()
    assert row["state"] == "failed"
    assert '"automatic_replay": false' in row["result_json"]
    assert FakeProvider.calls == []
