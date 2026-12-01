"""Bounded autonomous research loop with explicit execution adapters.

The controller coordinates proposal generation, approved experiment execution,
evidence assessment, and Pareto comparison. It never executes model-generated
code or grants host, network, or secret access. Execution is delegated to an
injected runner whose isolation and authorization remain external obligations.
"""
from __future__ import annotations

from collections.abc import Callable
from inspect import Parameter, signature
from typing import Any, Protocol

from pydantic import BaseModel, ConfigDict, Field

from model_council.engine.creative_research import (
    ExperimentAssessment,
    ExperimentEvidence,
    ExperimentPortfolioAssessment,
    ExperimentProposal,
    assess_experiment,
    rank_experiment_portfolio,
)
from model_council.engine.project_memory import ProjectMemoryStore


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
    memory_context: tuple[dict[str, Any], ...] = ()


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

        def close_failed_task(stage: str, error_type: str) -> None:
            if self.memory is not None and project_id is not None and task_id:
                self.memory.finish_task(
                    task_id=task_id,
                    project_id=project_id,
                    state="failed",
                    result={
                        "session_id": session_id,
                        "failure_stage": stage,
                        "error_type": error_type,
                        "automatic_replay": False,
                    },
                )

        cycles: list[ResearchCycle] = []
        evidence_records: list[ExperimentEvidence] = []
        seen_run_ids: set[str] = set()
        stop_reason = "iteration_budget_exhausted"

        for iteration in range(1, self.max_iterations + 1):
            memory_context: tuple[dict[str, Any], ...] = ()
            if self.memory is not None and project_id is not None and task_id:
                try:
                    query_parts = [objective]
                    for prior in evidence_records:
                        query_parts.append(prior.benchmark_suite)
                        query_parts.extend(metric.name for metric in prior.metrics)
                        query_parts.extend(prior.failure_notes)
                    query = " ".join(query_parts)
                    task_context = self.memory.get_task_context(
                        project_id=project_id, task_id=task_id, trusted_only=True,
                        limit=8,
                    )
                    search_results = self.memory.search(
                        project_id=project_id, query=query, limit=8,
                        trusted_only=True, task_id=task_id,
                    )
                    for item in search_results:
                        self.memory.attach_memory_to_task(
                            project_id=project_id, task_id=task_id,
                            memory_id=item["memory_id"], relation_type="context",
                        )
                    merged: dict[str, dict[str, Any]] = {}
                    for item in task_context:
                        merged[item["memory_id"]] = {
                            **item, "retrieval_origin": "task_link",
                        }
                    for item in search_results:
                        current = merged.get(item["memory_id"], {})
                        merged[item["memory_id"]] = {
                            **current, **item,
                            "retrieval_origin": (
                                "task_link+search" if current else "search"
                            ),
                        }
                    for anchor_id in tuple(merged)[:4]:
                        neighbors = self.memory.related_memories(
                            project_id=project_id, memory_id=anchor_id,
                            trusted_only=True, limit=2,
                        )
                        for neighbor in neighbors:
                            neighbor_id = neighbor["memory_id"]
                            relation = {
                                "anchor_memory_id": anchor_id,
                                "relation_type": neighbor["relation_type"],
                                "direction": neighbor["direction"],
                                "relation_metadata": neighbor["relation_metadata"],
                            }
                            current = merged.get(neighbor_id)
                            if current is None:
                                merged[neighbor_id] = {
                                    **neighbor,
                                    "retrieval_origin": "graph",
                                    "graph_relations": [],
                                }
                            else:
                                current["retrieval_origin"] = (
                                    current.get("retrieval_origin", "task_link")
                                    + "+graph"
                                )
                                current.setdefault("graph_relations", [])
                            merged[neighbor_id]["graph_relations"].append(
                                relation
                            )
                            self.memory.attach_memory_to_task(
                                project_id=project_id, task_id=task_id,
                                memory_id=neighbor_id, relation_type="context",
                            )
                    memory_context = tuple(merged.values())
                except Exception as exc:  # noqa: BLE001 - durable context boundary
                    close_failed_task("memory_retrieval", type(exc).__name__)
                    raise

            try:
                generator_kwargs = {
                    "objective": objective,
                    "proposal_id": session_id,
                    "iteration": iteration,
                    "prior_evidence": tuple(evidence_records),
                }
                try:
                    parameters = signature(self.proposal_generator).parameters
                    accepts_context = (
                        "memory_context" in parameters
                        or any(
                            item.kind == Parameter.VAR_KEYWORD
                            for item in parameters.values()
                        )
                    )
                except (TypeError, ValueError):
                    accepts_context = False
                if accepts_context:
                    generator_kwargs["memory_context"] = memory_context
                proposal = self.proposal_generator(**generator_kwargs)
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
                close_failed_task("proposal_validation", "ProposalSessionMismatch")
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
                        memory_context=memory_context,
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
                close_failed_task("evidence_validation", "EvidenceProposalMismatch")
                raise ValueError("Runner evidence does not match its proposal.")
            if evidence.run_id in seen_run_ids:
                close_failed_task("evidence_validation", "DuplicateRunId")
                raise ValueError("Experiment runner returned a duplicate run_id.")
            seen_run_ids.add(evidence.run_id)
            evidence_records.append(evidence)
            cycle = ResearchCycle(
                iteration=iteration,
                proposal=proposal,
                evidence=evidence,
                assessment=assess_experiment(evidence),
                memory_context=memory_context,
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
