"""Tests for the bounded autonomous research controller."""
import pytest

from model_council.engine.autonomous_research import AutonomousResearchEngine
from model_council.engine.creative_research import (
    ExperimentEvidence,
    ExperimentProposal,
    MetricComparison,
    MetricDirection,
)
from model_council.engine.project_memory import ProjectMemoryStore


def make_proposal(**overrides):
    values = {
        "proposal_id": "session-1",
        "title": "Explore a different strategy",
        "question": "Can a new strategy improve accuracy?",
        "hypothesis": "A revised ordering improves accuracy.",
        "success_criteria": ("Improve accuracy.",),
    }
    values.update(overrides)
    return ExperimentProposal(**values)


def make_evidence(run_id, *, candidate=0.9, proposal_id="session-1"):
    return ExperimentEvidence(
        run_id=run_id,
        proposal_id=proposal_id,
        code_revision="abcdef0123456",
        benchmark_suite="shared-suite-v1",
        metrics=(
            MetricComparison(
                name="accuracy",
                baseline=0.8,
                candidate=candidate,
                direction=MetricDirection.MAXIMIZE,
            ),
        ),
        sample_count=100,
        reproducible=True,
        independent_verification_passed=True,
        verifier_revision="123456789abcd",
    )

def test_research_loop_generates_executes_and_compares_candidates():
    generated = []
    executed = []

    def generator(*, objective, proposal_id, iteration, prior_evidence):
        generated.append((iteration, len(prior_evidence)))
        return make_proposal(title=f"Candidate {iteration}")

    def runner(proposal):
        executed.append(proposal.title)
        index = len(executed)
        return make_evidence(f"run-{index}", candidate=0.8 + index * 0.05)

    result = AutonomousResearchEngine(
        proposal_generator=generator,
        experiment_runner=runner,
        max_iterations=2,
    ).run(session_id="session-1", objective="Improve the search strategy.")

    assert generated == [(1, 0), (2, 1)]
    assert executed == ["Candidate 1", "Candidate 2"]
    assert len(result.cycles) == 2
    assert result.portfolio is not None
    assert result.portfolio.frontier_run_ids == ("run-2",)
    assert result.human_review_required
    assert result.stop_reason == "iteration_budget_exhausted"

def test_research_loop_stops_when_generator_declines():
    def generator(*, objective, proposal_id, iteration, prior_evidence):
        return None

    result = AutonomousResearchEngine(
        proposal_generator=generator,
        experiment_runner=lambda proposal: None,
        max_iterations=3,
    ).run(session_id="session-1", objective="Explore.")

    assert result.cycles == ()
    assert result.stop_reason == "generator_declined_further_candidates"

def test_research_loop_stops_and_records_runner_failure():
    def generator(*, objective, proposal_id, iteration, prior_evidence):
        return make_proposal()

    def runner(proposal):
        raise TimeoutError("sandbox timed out")

    result = AutonomousResearchEngine(
        proposal_generator=generator,
        experiment_runner=runner,
        max_iterations=3,
    ).run(session_id="session-1", objective="Explore.")

    assert len(result.cycles) == 1
    assert result.cycles[0].runner_error == "TimeoutError"
    assert result.cycles[0].evidence is None
    assert result.stop_reason == "experiment_runner_failed"

def test_research_loop_rejects_evidence_for_another_proposal():
    def generator(*, objective, proposal_id, iteration, prior_evidence):
        return make_proposal()

    def runner(proposal):
        return make_evidence("run-1", proposal_id="different-session")

    with pytest.raises(ValueError, match="does not match"):
        AutonomousResearchEngine(
            proposal_generator=generator,
            experiment_runner=runner,
        ).run(session_id="session-1", objective="Explore.")

def test_research_loop_rejects_duplicate_run_ids():
    def generator(*, objective, proposal_id, iteration, prior_evidence):
        return make_proposal()

    def runner(proposal):
        return make_evidence("same-run")

    with pytest.raises(ValueError, match="duplicate run_id"):
        AutonomousResearchEngine(
            proposal_generator=generator,
            experiment_runner=runner,
            max_iterations=2,
        ).run(session_id="session-1", objective="Explore.")

def test_research_loop_bounds_iteration_budget():
    with pytest.raises(ValueError, match="between 1 and 20"):
        AutonomousResearchEngine(
            proposal_generator=lambda **kwargs: None,
            experiment_runner=lambda proposal: None,
            max_iterations=21,
        )

def test_research_loop_rejects_generator_changing_session_identity():
    def generator(*, objective, proposal_id, iteration, prior_evidence):
        return make_proposal(proposal_id="other-session")

    with pytest.raises(ValueError, match="session proposal_id"):
        AutonomousResearchEngine(
            proposal_generator=generator,
            experiment_runner=lambda proposal: None,
        ).run(session_id="session-1", objective="Explore.")

def test_rejected_candidate_is_not_added_to_pareto_frontier():
    def generator(*, objective, proposal_id, iteration, prior_evidence):
        return make_proposal() if iteration == 1 else None

    def runner(proposal):
        return make_evidence("rejected", candidate=0.7)

    result = AutonomousResearchEngine(
        proposal_generator=generator,
        experiment_runner=runner,
    ).run(session_id="session-1", objective="Explore.")

    assert result.portfolio is None
    assert result.cycles[0].assessment is not None
    assert not result.cycles[0].assessment.eligible_for_human_review

def test_research_loop_persists_checkpoints_and_requires_review(tmp_path):
    memory = ProjectMemoryStore(tmp_path / "research.sqlite3")

    def generator(*, objective, proposal_id, iteration, prior_evidence):
        return make_proposal() if iteration == 1 else None

    def runner(proposal):
        return make_evidence("durable-run")

    result = AutonomousResearchEngine(
        proposal_generator=generator,
        experiment_runner=runner,
        memory=memory,
    ).run(
        session_id="session-1",
        project_id="project-a",
        objective="Explore and preserve evidence.",
    )

    assert result.task_id
    stored = memory.get_task(task_id=result.task_id, project_id="project-a")
    assert stored["state"] == "needs_review"
    assert stored["result"]["session_id"] == "session-1"
    assert {item["stage"] for item in stored["checkpoints"]} == {
        "experiment",
        "research_summary",
    }

def test_durable_research_requires_project_id(tmp_path):
    engine = AutonomousResearchEngine(
        proposal_generator=lambda **kwargs: None,
        experiment_runner=lambda proposal: None,
        memory=ProjectMemoryStore(tmp_path / "research.sqlite3"),
    )
    with pytest.raises(ValueError, match="project_id is required"):
        engine.run(session_id="session-1", objective="Explore.")

def test_generator_failure_closes_durable_task_without_replay(tmp_path):
    memory = ProjectMemoryStore(tmp_path / "research.sqlite3")

    def generator(**kwargs):
        raise RuntimeError("proposal service unavailable")

    engine = AutonomousResearchEngine(
        proposal_generator=generator,
        experiment_runner=lambda proposal: None,
        memory=memory,
    )
    with pytest.raises(RuntimeError, match="unavailable"):
        engine.run(
            session_id="session-failure",
            project_id="project-a",
            objective="Explore safely.",
        )
    with memory._connect() as db:
        row = db.execute(
            "SELECT task_id, state, result_json FROM task_runs WHERE project_id=?",
            ("project-a",),
        ).fetchone()
    assert row["state"] == "failed"
    assert '"automatic_replay": false' in row["result_json"]



def test_research_loop_supplies_trusted_project_memory_with_provenance(tmp_path):
    memory = ProjectMemoryStore(tmp_path / "research.sqlite3")
    trusted_id = memory.remember(
        project_id="project-a",
        content="Verified proof strategy uses invariant decomposition.",
        source_ref="paper:invariant-method",
        source_version="rev-3",
        trust_level="verified",
        metadata={"kind": "strategy"},
    )
    memory.remember(
        project_id="project-a",
        content="Unverified proof strategy uses random guessing.",
        source_ref="note:unverified",
        source_version="rev-1",
        trust_level="unverified",
    )
    refutation_id = memory.remember(
        project_id="project-a",
        content="Verified counterexample refutes invariant decomposition in this case.",
        source_ref="paper:counterexample",
        source_version="rev-2",
        trust_level="verified",
    )
    memory.relate(
        project_id="project-a",
        source_memory_id=trusted_id,
        target_memory_id=refutation_id,
        relation_type="refutes",
        metadata={"scope": "counterexample-family"},
    )
    memory.remember(
        project_id="project-b",
        content="Verified proof strategy uses invariant decomposition.",
        source_ref="other-project:method",
        source_version="rev-1",
        trust_level="verified",
    )
    memory.remember(
        project_id="project-a",
        content="Verified proof strategy uses obsolete induction.",
        source_ref="paper:obsolete",
        source_version="rev-1",
        trust_level="verified",
    )
    memory.invalidate(project_id="project-a", source_ref="paper:obsolete")

    received = []

    def generator(
        *, objective, proposal_id, iteration, prior_evidence, memory_context
    ):
        received.append(memory_context)
        return make_proposal() if iteration == 1 else None

    result = AutonomousResearchEngine(
        proposal_generator=generator,
        experiment_runner=lambda proposal: make_evidence("memory-run"),
        max_iterations=1,
        memory=memory,
    ).run(
        session_id="session-1",
        project_id="project-a",
        objective="Find a proof strategy using invariant decomposition.",
    )

    assert len(received) == 1
    by_id = {item["memory_id"]: item for item in received[0]}
    assert set(by_id) == {trusted_id, refutation_id}
    item = by_id[trusted_id]
    assert item["trust_level"] == "verified"
    assert item["source_ref"] == "paper:invariant-method"
    assert item["source_version"] == "rev-3"
    assert item["retrieval_origin"] == "search+graph"
    counterevidence = by_id[refutation_id]
    assert counterevidence["trust_level"] == "verified"
    assert counterevidence["source_ref"] == "paper:counterexample"
    assert counterevidence["retrieval_origin"] == "search+graph"
    assert counterevidence["graph_relations"][0]["relation_type"] == "refutes"
    assert counterevidence["graph_relations"][0]["direction"] == "outgoing"
    assert result.cycles[0].memory_context == received[0]


def test_research_loop_keeps_memory_retrieval_task_scoped(tmp_path):
    memory = ProjectMemoryStore(tmp_path / "research.sqlite3")
    memory_id = memory.remember(
        project_id="project-a",
        content="Verified algebraic invariant method for proof search.",
        source_ref="book:algebra",
        source_version="edition-2",
        trust_level="user_confirmed",
    )
    contexts = []

    def generator(
        *, objective, proposal_id, iteration, prior_evidence, memory_context
    ):
        contexts.append(memory_context)
        return make_proposal() if iteration == 1 else None

    AutonomousResearchEngine(
        proposal_generator=generator,
        experiment_runner=lambda proposal: make_evidence("task-context-run"),
        memory=memory,
    ).run(
        session_id="session-1",
        project_id="project-a",
        objective="Explore algebraic invariant methods.",
    )

    assert contexts[0][0]["memory_id"] == memory_id
    assert contexts[0][0]["trust_level"] == "user_confirmed"
    with memory._connect() as db:
        link = db.execute(
            "SELECT relation_type FROM task_memory_links WHERE memory_id=?",
            (memory_id,),
        ).fetchone()
    assert link["relation_type"] == "context"



def test_runner_failure_is_persisted_as_a_checkpoint(tmp_path):
    memory = ProjectMemoryStore(tmp_path / "research.sqlite3")

    def generator(*, objective, proposal_id, iteration, prior_evidence):
        return make_proposal(proposal_id=proposal_id)

    def runner(proposal):
        raise TimeoutError("runner timeout")

    result = AutonomousResearchEngine(
        proposal_generator=generator,
        experiment_runner=runner,
        memory=memory,
    ).run(
        session_id="session-runner-failure",
        project_id="project-a",
        objective="Preserve failed attempts.",
    )

    stored = memory.get_task(task_id=result.task_id, project_id="project-a")
    failure = next(
        item for item in stored["checkpoints"]
        if item["stage"] == "experiment_runner_failure"
    )
    assert failure["state"] == "failed"
    assert failure["notes"]["error_type"] == "TimeoutError"
    assert failure["notes"]["automatic_replay"] is False
    assert stored["state"] == "needs_review"


def test_invalid_proposal_closes_durable_task(tmp_path):
    memory = ProjectMemoryStore(tmp_path / "research.sqlite3")
    engine = AutonomousResearchEngine(
        proposal_generator=lambda **kwargs: make_proposal(proposal_id="wrong-session"),
        experiment_runner=lambda proposal: make_evidence("unused"),
        memory=memory,
    )

    with pytest.raises(ValueError, match="session proposal_id"):
        engine.run(
            session_id="session-invalid-proposal",
            project_id="project-a",
            objective="Reject invalid proposal identity.",
        )

    with memory._connect() as db:
        task_id = db.execute(
            "SELECT task_id FROM task_runs WHERE project_id=?",
            ("project-a",),
        ).fetchone()["task_id"]
    stored = memory.get_task(task_id=task_id, project_id="project-a")
    assert stored["state"] == "failed"
    assert stored["result"]["failure_stage"] == "proposal_validation"
    assert stored["result"]["automatic_replay"] is False


def test_mismatched_runner_evidence_closes_durable_task(tmp_path):
    memory = ProjectMemoryStore(tmp_path / "research.sqlite3")
    engine = AutonomousResearchEngine(
        proposal_generator=lambda **kwargs: make_proposal(
            proposal_id=kwargs["proposal_id"]
        ),
        experiment_runner=lambda proposal: make_evidence(
            "wrong-evidence", proposal_id="another-session"
        ),
        memory=memory,
    )

    with pytest.raises(ValueError, match="does not match"):
        engine.run(
            session_id="session-invalid-evidence",
            project_id="project-a",
            objective="Reject evidence bound to another proposal.",
        )

    with memory._connect() as db:
        task_id = db.execute(
            "SELECT task_id FROM task_runs WHERE project_id=?",
            ("project-a",),
        ).fetchone()["task_id"]
    stored = memory.get_task(task_id=task_id, project_id="project-a")
    assert stored["state"] == "failed"
    assert stored["result"]["failure_stage"] == "evidence_validation"
    assert stored["result"]["automatic_replay"] is False
