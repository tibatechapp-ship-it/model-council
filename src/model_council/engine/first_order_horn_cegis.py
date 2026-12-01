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
    _build_rule,
    induce_relational_horn_rules,
)
from model_council.engine.first_order_model_finder import FiniteModelCertificate
from model_council.engine.first_order_resolution_search import (
    FirstOrderEntailmentResult,
    prove_first_order_entailment,
)


class HornRefinementTrace(BaseModel):
    """Auditable link from a verified counterexample to a strengthened rule."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    parent_candidate_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    counterexample_context_id: str
    counterexample_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    refined_candidate_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    added_body_atom: str
    witness_assignment: tuple[tuple[str, int], ...]
    witness_domain_size: int = Field(ge=1)
    added_atom_truth_at_witness: bool = False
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



def _parse_atom(atom: str) -> tuple[str, tuple[str, ...]]:
    relation, separator, arguments = atom.partition("(")
    if not separator or not arguments.endswith(")"):
        raise ValueError(f"Invalid generated atom: {atom}")
    values = tuple(item.strip() for item in arguments[:-1].split(","))
    if not relation or not values or any(not item for item in values):
        raise ValueError(f"Invalid generated atom: {atom}")
    return relation, values


def _model_atom_value(
    atom: str,
    assignment: dict[str, int],
    model: FiniteModelCertificate,
) -> bool:
    relation, variables = _parse_atom(atom)
    interpretation = next(
        item for item in model.predicates
        if item.symbol == relation and item.arity == len(variables)
    )
    index = 0
    for name in variables:
        index = index * model.domain_size + assignment[name]
    return interpretation.truth_table[index]


def _counterexample_assignment(
    candidate: HornRuleCandidate,
    outcome: FirstOrderEntailmentResult,
) -> dict[str, int] | None:
    model = outcome.model_certificate
    if (
        outcome.status != "not_entailed_verified"
        or model is None
        or outcome.model_verification is None
        or not outcome.model_verification.valid
    ):
        return None
    standardized_to_source = dict(outcome.standardized_variable_bindings)
    skolem_to_standardized = dict(outcome.skolem_bindings)
    zero_arity_values = {
        item.symbol: item.values[0]
        for item in model.functions
        if item.arity == 0 and len(item.values) == 1
    }
    assignment: dict[str, int] = {}
    for skolem, standardized in skolem_to_standardized.items():
        source = standardized_to_source.get(standardized)
        value = zero_arity_values.get(skolem)
        if source is not None and value is not None:
            assignment[source] = value
    if set(candidate.variables) != set(assignment):
        return None
    try:
        if not all(
            _model_atom_value(atom, assignment, model)
            for atom in candidate.body_atoms
        ):
            return None
        if _model_atom_value(candidate.head_atom, assignment, model):
            return None
    except (KeyError, StopIteration, ValueError):
        return None
    return assignment


def _verified_counterexamples(
    seed: HornRuleCandidate,
    refinement_contexts: tuple[RelationPremiseContext, ...],
    *,
    max_resolution_steps: int,
    max_clauses: int,
    max_model_domain_size: int,
    max_model_interpretations: int,
    max_model_assignment_checks: int,
) -> tuple[tuple[str, str, dict[str, int], int, FiniteModelCertificate], ...]:
    body = tuple(_parse_atom(item) for item in seed.body_atoms)
    head = _parse_atom(seed.head_atom)
    conjecture, _ = _build_rule(body, head)
    evidence_by_context = {
        item.context_id: item
        for item in seed.holdout_evidence
        if item.status == "refuted_by_finite_model"
        and item.countermodel_digest is not None
    }
    witnesses = []
    for context in refinement_contexts:
        evidence = evidence_by_context.get(context.context_id)
        if evidence is None:
            continue
        outcome = prove_first_order_entailment(
            context.premises,
            conjecture,
            max_resolution_steps=max_resolution_steps,
            max_clauses=max_clauses,
            max_model_domain_size=max_model_domain_size,
            max_model_interpretations=max_model_interpretations,
            max_model_assignment_checks=max_model_assignment_checks,
        )
        if outcome.model_certificate is None:
            continue
        digest = _digest(outcome.model_certificate.model_dump(mode="json"))
        if digest != evidence.countermodel_digest:
            continue
        assignment = _counterexample_assignment(seed, outcome)
        if assignment is not None:
            witnesses.append((
                context.context_id,
                digest,
                assignment,
                outcome.model_certificate.domain_size,
                outcome.model_certificate,
            ))
    return tuple(witnesses)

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
    trace_map: dict[tuple[str, str, str], HornRefinementTrace] = {}
    verified_counterexample_witnesses = 0

    for seed in counterexample_seeds:
        seed_atom = seed.body_atoms[0]
        witnesses = _verified_counterexamples(
            seed,
            refinement_contexts,
            max_resolution_steps=max_resolution_steps,
            max_clauses=max_clauses,
            max_model_domain_size=max_model_domain_size,
            max_model_interpretations=max_model_interpretations,
            max_model_assignment_checks=max_model_assignment_checks,
        )
        if not witnesses:
            continue
        verified_counterexample_witnesses += len(witnesses)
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
            added = next(atom for atom in candidate.body_atoms if atom != seed_atom)
            _, added_variables = _parse_atom(added)
            if not set(added_variables).issubset(seed.variables):
                continue
            blocking_witnesses = tuple(
                witness for witness in witnesses
                if not _model_atom_value(added, witness[2], witness[4])
            )
            if not blocking_witnesses:
                continue

            selected[candidate.conjecture_digest] = candidate.model_copy(
                update={
                    "holdout_evidence": blind_evidence,
                    "status": status,
                    "assurance": assurance,
                }
            )
            for context_id, countermodel_digest, assignment, domain_size, _model in blocking_witnesses:
                trace = HornRefinementTrace(
                    parent_candidate_digest=seed.conjecture_digest,
                    counterexample_context_id=context_id,
                    counterexample_digest=countermodel_digest,
                    refined_candidate_digest=candidate.conjecture_digest,
                    added_body_atom=added,
                    witness_assignment=tuple(sorted(assignment.items())),
                    witness_domain_size=domain_size,
                    added_atom_truth_at_witness=False,
                )
                trace_map[
                    (seed.conjecture_digest, context_id, candidate.conjecture_digest)
                ] = trace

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
        verified_counterexamples=verified_counterexample_witnesses,
        refinement_candidates_examined=expanded.examined_candidates,
        refined_candidates=candidates,
        refinement_traces=traces,
        blind_verified=sum(c.status == "held_out_verified" for c in candidates),
        blind_refuted=sum(c.status == "held_out_refuted" for c in candidates),
        blind_unknown=sum(c.status == "held_out_unknown" for c in candidates),
        experiment_digest=_digest(experiment),
    )
