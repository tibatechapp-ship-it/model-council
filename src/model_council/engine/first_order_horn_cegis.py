"""Counterexample-guided refinement for bounded relational Horn rules.

Refinement contexts are a dedicated development set. Blind holdout contexts
are evaluated only after refinement and cannot influence candidate selection.
"""
from __future__ import annotations

import hashlib
import json

from pydantic import BaseModel, ConfigDict, Field

from model_council.engine.first_order_cross_context_generalization import (
    RelationPremiseContext,
    _validate_contexts,
)
from model_council.engine.first_order_horn_rule_induction import (
    HornRuleCandidate,
    induce_relational_horn_rules,
)


class HornRefinementTrace(BaseModel):
    """Auditable link from a verified counterexample to a strengthened rule."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    parent_candidate_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    counterexample_context_id: str
    counterexample_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    refined_candidate_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    added_body_atom: str
    refinement_operator: str = "add_body_atom_to_block_counterexample_trigger"


class CounterexampleGuidedHornReport(BaseModel):
    """Two-stage CEGIS result with a separate blind holdout channel."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    training_context_ids: tuple[str, ...]
    refinement_context_ids: tuple[str, ...]
    blind_holdout_context_ids: tuple[str, ...]
    seed_candidates_examined: int = Field(ge=0)
    verified_counterexamples: int = Field(ge=0)
    refinement_candidates_examined: int = Field(ge=0)
    refined_candidates: tuple[HornRuleCandidate, ...]
    refinement_traces: tuple[HornRefinementTrace, ...]
    blind_verified: int = Field(ge=0)
    blind_refuted: int = Field(ge=0)
    blind_unknown: int = Field(ge=0)
    experiment_digest: str = Field(pattern=r"^[0-9a-f]{64}$")


def _digest(value: object) -> str:
    encoded = json.dumps(
        value, ensure_ascii=True, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def refine_relational_horn_rules_with_counterexamples(
    training_contexts: tuple[RelationPremiseContext, ...],
    refinement_contexts: tuple[RelationPremiseContext, ...],
    blind_holdout_contexts: tuple[RelationPremiseContext, ...],
    *,
    variable_pool: tuple[str, ...] = ("x", "y", "z"),
    min_training_contexts: int = 2,
    max_candidates: int = 4_096,
    max_entailment_checks: int = 128,
    max_resolution_steps: int = 2_000,
    max_clauses: int = 1_000,
    max_model_domain_size: int = 2,
    max_model_interpretations: int = 2_000,
    max_model_assignment_checks: int = 20_000,
) -> CounterexampleGuidedHornReport:
    """Use verified one-atom counterexamples to guide two-atom refinements.

    A refined candidate must preserve the seed head, contain its original body
    atom plus one added atom, be supported by training proofs, and be proved in
    every refinement context. Unknown refinement evidence is not acceptance.
    Blind holdout evidence is separated after evaluation and never guides the
    refinement operator.
    """
    _validate_contexts(training_contexts, "training")
    _validate_contexts(refinement_contexts, "refinement")
    _validate_contexts(blind_holdout_contexts, "blind holdout")
    all_contexts = training_contexts + refinement_contexts + blind_holdout_contexts
    ids = [item.context_id for item in all_contexts]
    if len(set(ids)) != len(ids):
        raise ValueError("Training, refinement, and blind holdout IDs must be unique.")
    if not 1 <= min_training_contexts <= len(training_contexts):
        raise ValueError("min_training_contexts must fit the training context count.")
    if not 1 <= max_candidates <= 4_096:
        raise ValueError("max_candidates must be between 1 and 4,096.")

    budgets = {
        "variable_pool": variable_pool,
        "min_training_contexts": min_training_contexts,
        "max_candidates": max_candidates,
        "max_entailment_checks": max_entailment_checks,
        "max_resolution_steps": max_resolution_steps,
        "max_clauses": max_clauses,
        "max_model_domain_size": max_model_domain_size,
        "max_model_interpretations": max_model_interpretations,
        "max_model_assignment_checks": max_model_assignment_checks,
    }
    seeds = induce_relational_horn_rules(
        training_contexts, refinement_contexts, max_body_atoms=1, **budgets
    )
    counterexample_seeds = [
        item for item in seeds.candidates if item.status == "held_out_refuted"
    ]

    refinement_and_blind = refinement_contexts + blind_holdout_contexts
    expanded = induce_relational_horn_rules(
        training_contexts, refinement_and_blind, max_body_atoms=2, **budgets
    )
    refinement_ids = {item.context_id for item in refinement_contexts}
    blind_ids = {item.context_id for item in blind_holdout_contexts}
    selected: dict[str, HornRuleCandidate] = {}
    trace_map: dict[tuple[str, str], HornRefinementTrace] = {}

    for seed in counterexample_seeds:
        seed_atom = seed.body_atoms[0]
        for candidate in expanded.candidates:
            if (
                len(candidate.body_atoms) != 2
                or seed_atom not in candidate.body_atoms
                or candidate.head_atom != seed.head_atom
            ):
                continue
            refinement_evidence = tuple(
                item for item in candidate.holdout_evidence
                if item.context_id in refinement_ids
            )
            if (
                len(refinement_evidence) != len(refinement_ids)
                or any(item.status != "proved" for item in refinement_evidence)
            ):
                continue
            blind_evidence = tuple(
                item for item in candidate.holdout_evidence
                if item.context_id in blind_ids
            )
            if len(blind_evidence) != len(blind_ids):
                continue

            if any(item.status == "refuted_by_finite_model" for item in blind_evidence):
                status = "held_out_refuted"
                assurance = "A blind holdout context contains a verified finite countermodel."
            elif all(item.status == "proved" for item in blind_evidence):
                status = "held_out_verified"
                assurance = (
                    "Every blind holdout context has an independently replayed proof; "
                    "this is finite-suite evidence only."
                )
            else:
                status = "held_out_unknown"
                assurance = (
                    "Blind holdout evidence is incomplete; unknown is not support."
                )
            selected[candidate.conjecture_digest] = candidate.model_copy(
                update={
                    "holdout_evidence": blind_evidence,
                    "status": status,
                    "assurance": assurance,
                }
            )

            added = next(atom for atom in candidate.body_atoms if atom != seed_atom)
            for evidence in seed.holdout_evidence:
                if (
                    evidence.context_id in refinement_ids
                    and evidence.status == "refuted_by_finite_model"
                    and evidence.countermodel_digest is not None
                ):
                    trace = HornRefinementTrace(
                        parent_candidate_digest=seed.conjecture_digest,
                        counterexample_context_id=evidence.context_id,
                        counterexample_digest=evidence.countermodel_digest,
                        refined_candidate_digest=candidate.conjecture_digest,
                        added_body_atom=added,
                    )
                    trace_map[(seed.conjecture_digest, candidate.conjecture_digest)] = trace

    candidates = tuple(selected[key] for key in sorted(selected))
    traces = tuple(trace_map[key] for key in sorted(trace_map))
    experiment = {
        "training": [
            {"id": c.context_id, "premises": [p.model_dump(mode="json") for p in c.premises]}
            for c in training_contexts
        ],
        "refinement": [
            {"id": c.context_id, "premises": [p.model_dump(mode="json") for p in c.premises]}
            for c in refinement_contexts
        ],
        "blind_holdout": [
            {"id": c.context_id, "premises": [p.model_dump(mode="json") for p in c.premises]}
            for c in blind_holdout_contexts
        ],
        "budgets": budgets,
    }
    return CounterexampleGuidedHornReport(
        training_context_ids=tuple(c.context_id for c in training_contexts),
        refinement_context_ids=tuple(c.context_id for c in refinement_contexts),
        blind_holdout_context_ids=tuple(c.context_id for c in blind_holdout_contexts),
        seed_candidates_examined=seeds.examined_candidates,
        verified_counterexamples=len(counterexample_seeds),
        refinement_candidates_examined=expanded.examined_candidates,
        refined_candidates=candidates,
        refinement_traces=traces,
        blind_verified=sum(c.status == "held_out_verified" for c in candidates),
        blind_refuted=sum(c.status == "held_out_refuted" for c in candidates),
        blind_unknown=sum(c.status == "held_out_unknown" for c in candidates),
        experiment_digest=_digest(experiment),
    )
