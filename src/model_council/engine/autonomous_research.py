"""Bounded autonomous research loop with explicit execution adapters.

The controller coordinates proposal generation, approved experiment execution,
evidence assessment, and Pareto comparison. It never executes model-generated
code or grants host, network, or secret access. Execution is delegated to an
injected runner whose isolation and authorization remain external obligations.
"""
from __future__ import annotations

from collections.abc import Callable
from typing import Protocol

from pydantic import BaseModel, ConfigDict, Field

from model_council.engine.project_memory import ProjectMemoryStore
from model_council.engine.creative_research import (
    ExperimentAssessment,
    ExperimentEvidence,
    ExperimentPortfolioAssessment,
    ExperimentProposal,
    assess_experiment,
    rank_experiment_portfolio,
)


class ProposalGenerator(Protocol):
    def __call__(
        self,
        *,
        objective: str,
        proposal_id: str,
        iteration: int,
        prior_evidence: tuple[ExperimentEvidence, ...],
    ) -> ExperimentProposal | None: ...


class ApprovedExperimentRunner(Protocol):
    def __call__(
        self, proposal: ExperimentProposal
    ) -> ExperimentEvidence: ...


class ResearchCycle(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    iteration: int = Field(ge=1)
    proposal: ExperimentProposal
    evidence: ExperimentEvidence | None = None
    assessment: ExperimentAssessment | None = None
    runner_error: str | None = None


class ResearchSessionResult(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    session_id: str = Field(min_length=1, max_length=100)
    task_id: str | None = None
    objective: str = Field(min_length=1, max_length=4000)
    cycles: tuple[ResearchCycle, ...]
    portfolio: ExperimentPortfolioAssessment | None = None
    stop_reason: str
    human_review_required: bool = True


class AutonomousResearchEngine:
    """Run a bounded discovery loop through explicitly injected adapters."""

    def __init__(
        self,
        *,
        proposal_generator: ProposalGenerator,
        experiment_runner: ApprovedExperimentRunner,
        max_iterations: int = 5,
        memory: ProjectMemoryStore | None = None,
    ) -> None:
        if not 1 <= max_iterations <= 20:
            raise ValueError("max_iterations must be between 1 and 20.")
        self.proposal_generator = proposal_generator
        self.experiment_runner = experiment_runner
        self.max_iterations = max_iterations
        self.memory = memory

    def _fail_task(
        self,
        *,
        task_id: str | None,
        project_id: str | None,
        session_id: str,
        stage: str,
        error: Exception,
    ) -> None:
        if self.memory is None or project_id is None or task_id is None:
            return
        self.memory.finish_task(
            task_id=task_id,
            project_id=project_id,
            state="failed",
            result={
                "session_id": session_id,
                "failure_stage": stage,
                "error_type": type(error).__name__,
                "automatic_replay": False,
            },
        )

    def run(
        self,
        *,
        session_id: str,
        objective: str,
        project_id: str | None = None,
    ) -> ResearchSessionResult:
        if not session_id.strip():
            raise ValueError("session_id must not be empty.")
        if not objective.strip():
            raise ValueError("objective must not be empty.")

        if self.memory is not None and not (project_id and project_id.strip()):
            raise ValueError("project_id is required when durable memory is enabled.")
        task_id = (
            self.memory.start_task(project_id=project_id, objective=objective)
            if self.memory is not None and project_id is not None
            else None
        )
        cycles: list[ResearchCycle] = []
        evidence_records: list[ExperimentEvidence] = []
        seen_run_ids: set[str] = set()
        stop_reason = "iteration_budget_exhausted"

        for iteration in range(1, self.max_iterations + 1):
            try:
                proposal = self.proposal_generator(
                    objective=objective,
                    proposal_id=session_id,
                    iteration=iteration,
                    prior_evidence=tuple(evidence_records),
                )
            except Exception as exc:  # noqa: BLE001 - proposal adapter boundary
                if self.memory is not None and project_id is not None and task_id:
                    self.memory.finish_task(
                        task_id=task_id,
                        project_id=project_id,
                        state="failed",
                        result={
                            "session_id": session_id,
                            "failure_stage": "proposal_generation",
                            "error_type": type(exc).__name__,
                            "automatic_replay": False,
                        },
                    )
                raise
            if proposal is None:
                stop_reason = "generator_declined_further_candidates"
                break
            if proposal.proposal_id != session_id:
                error = ValueError(
                    "Every candidate in a session must use its session proposal_id."
                )
                self._fail_task(
                    task_id=task_id,
                    project_id=project_id,
                    session_id=session_id,
                    stage="proposal_validation",
                    error=error,
                )
                raise error

            try:
                evidence = self.experiment_runner(proposal)
            except Exception as exc:  # noqa: BLE001 - explicit adapter boundary
                cycles.append(
                    ResearchCycle(
                        iteration=iteration,
                        proposal=proposal,
                        runner_error=type(exc).__name__,
                    )
                )
                if self.memory is not None and project_id is not None and task_id:
                    self.memory.checkpoint(
                        task_id=task_id,
                        project_id=project_id,
                        stage="experiment_runner_failure",
                        state="failed",
                        notes={
                            "iteration": iteration,
                            "proposal_id": proposal.proposal_id,
                            "error_type": type(exc).__name__,
                            "automatic_replay": False,
                        },
                    )
                stop_reason = "experiment_runner_failed"
                break

            if evidence.proposal_id != proposal.proposal_id:
                error = ValueError("Runner evidence does not match its proposal.")
                self._fail_task(
                    task_id=task_id,
                    project_id=project_id,
                    session_id=session_id,
                    stage="evidence_validation",
                    error=error,
                )
                raise error
            if evidence.run_id in seen_run_ids:
                error = ValueError("Experiment runner returned a duplicate run_id.")
                self._fail_task(
                    task_id=task_id,
                    project_id=project_id,
                    session_id=session_id,
                    stage="evidence_validation",
                    error=error,
                )
                raise error
            seen_run_ids.add(evidence.run_id)
            evidence_records.append(evidence)
            cycle = ResearchCycle(
                iteration=iteration,
                proposal=proposal,
                evidence=evidence,
                assessment=assess_experiment(evidence),
            )
            cycles.append(cycle)
            if self.memory is not None and project_id is not None and task_id:
                self.memory.checkpoint(
                    task_id=task_id,
                    project_id=project_id,
                    stage="experiment",
                    state=cycle.assessment.decision.value,
                    notes=cycle.model_dump(mode="json"),
                )

        eligible = tuple(
            item
            for item in evidence_records
            if assess_experiment(item).eligible_for_human_review
        )
        portfolio = (
            rank_experiment_portfolio(eligible) if eligible else None
        )
        result = ResearchSessionResult(
            session_id=session_id,
            task_id=task_id,
            objective=objective,
            cycles=tuple(cycles),
            portfolio=portfolio,
            stop_reason=stop_reason,
        )
        if self.memory is not None and project_id is not None and task_id:
            self.memory.checkpoint(
                task_id=task_id,
                project_id=project_id,
                stage="research_summary",
                state="completed",
                notes={
                    "stop_reason": result.stop_reason,
                    "cycle_count": len(result.cycles),
                    "frontier_run_ids": (
                        list(result.portfolio.frontier_run_ids)
                        if result.portfolio is not None
                        else []
                    ),
                },
            )
            self.memory.finish_task(
                task_id=task_id,
                project_id=project_id,
                state="needs_review",
                result=result.model_dump(mode="json"),
            )
        return result
