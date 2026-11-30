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
    ) -> None:
        if not 1 <= max_iterations <= 20:
            raise ValueError("max_iterations must be between 1 and 20.")
        self.proposal_generator = proposal_generator
        self.experiment_runner = experiment_runner
        self.max_iterations = max_iterations

    def run(self, *, session_id: str, objective: str) -> ResearchSessionResult:
        if not session_id.strip():
            raise ValueError("session_id must not be empty.")
        if not objective.strip():
            raise ValueError("objective must not be empty.")

        cycles: list[ResearchCycle] = []
        evidence_records: list[ExperimentEvidence] = []
        seen_run_ids: set[str] = set()
        stop_reason = "iteration_budget_exhausted"

        for iteration in range(1, self.max_iterations + 1):
            proposal = self.proposal_generator(
                objective=objective,
                proposal_id=session_id,
                iteration=iteration,
                prior_evidence=tuple(evidence_records),
            )
            if proposal is None:
                stop_reason = "generator_declined_further_candidates"
                break
            if proposal.proposal_id != session_id:
                raise ValueError(
                    "Every candidate in a session must use its session proposal_id."
                )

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
                stop_reason = "experiment_runner_failed"
                break

            if evidence.proposal_id != proposal.proposal_id:
                raise ValueError("Runner evidence does not match its proposal.")
            if evidence.run_id in seen_run_ids:
                raise ValueError("Experiment runner returned a duplicate run_id.")
            seen_run_ids.add(evidence.run_id)
            evidence_records.append(evidence)
            cycles.append(
                ResearchCycle(
                    iteration=iteration,
                    proposal=proposal,
                    evidence=evidence,
                    assessment=assess_experiment(evidence),
                )
            )

        eligible = tuple(
            item
            for item in evidence_records
            if item.reproducible
            and item.independent_verification_passed
            and not item.failure_notes
        )
        portfolio = (
            rank_experiment_portfolio(eligible) if eligible else None
        )
        return ResearchSessionResult(
            session_id=session_id,
            objective=objective,
            cycles=tuple(cycles),
            portfolio=portfolio,
            stop_reason=stop_reason,
        )
