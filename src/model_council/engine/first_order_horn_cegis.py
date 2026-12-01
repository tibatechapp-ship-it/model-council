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
    _binary_relations,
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


class HornWitnessExtractionRejection(BaseModel):
    """Structured reason why a verified model did not yield a rule witness."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    candidate_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    context_id: str
    reason: str
    skolem_symbol: str | None = None
    dependency_variables: tuple[str, ...] = ()
    expected_arity: int | None = Field(default=None, ge=0)
    actual_arity: int | None = Field(default=None, ge=0)


class CounterexampleGuidedHornReport(BaseModel):
    """Two-stage CEGIS result with a separate blind holdout channel."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    training_context_ids: tuple[str, ...]
    refinement_context_ids: tuple[str, ...]
    blind_holdout_context_ids: tuple[str, ...]
    seed_candidates_examined: int = Field(ge=0)
    verified_counterexamples: int = Field(ge=0)
    refinement_candidates_examined: int = Field(ge=0)
    seed_candidate_atom_templates: int = Field(default=0, ge=0)
    seed_candidate_body_combinations_considered: int = Field(default=0, ge=0)
    seed_candidate_body_combinations_rejected_disconnected: int = Field(default=0, ge=0)
    seed_candidate_head_pairs_considered: int = Field(default=0, ge=0)
    seed_candidate_shapes_emitted: int = Field(default=0, ge=0)
    guided_generation_attempts: int = Field(default=0, ge=0)
    guided_generation_structural_rejections: int = Field(default=0, ge=0)
    guided_generation_witness_atom_checks: int = Field(default=0, ge=0)
    guided_generation_witness_blocked_attempts: int = Field(default=0, ge=0)
    guided_generation_unique_shapes: int = Field(default=0, ge=0)
    refined_candidates: tuple[HornRuleCandidate, ...]
    refinement_traces: tuple[HornRefinementTrace, ...]
    witness_extraction_rejections: tuple[HornWitnessExtractionRejection, ...] = ()
    blind_verified: int = Field(ge=0)
    blind_refuted: int = Field(ge=0)
    blind_unknown: int = Field(ge=0)
    training_entailment_checks: int = Field(ge=0)
    training_support_resolution_steps: int = Field(default=0, ge=0)
    training_support_model_search_interpretations: int = Field(default=0, ge=0)
    training_support_model_search_assignment_checks: int = Field(default=0, ge=0)
    training_support_model_verification_assignment_checks: int = Field(default=0, ge=0)
    training_support_clausification_expression_nodes: int = Field(default=0, ge=0)
    training_support_clausification_recursive_calls: int = Field(default=0, ge=0)
    training_support_clausification_distribution_pairs: int = Field(default=0, ge=0)
    training_support_clausification_normalization_calls: int = Field(default=0, ge=0)
    training_support_clausification_output_clauses: int = Field(default=0, ge=0)
    training_support_clausification_output_literals: int = Field(default=0, ge=0)
    training_support_binary_resolution_unification_attempts: int = Field(default=0, ge=0)
    training_support_subsumption_calls: int = Field(default=0, ge=0)
    training_support_subsumption_literal_match_attempts: int = Field(default=0, ge=0)
    holdout_resolution_steps: int = Field(ge=0)
    holdout_model_assignment_checks: int = Field(ge=0)
    counterexample_replay_resolution_steps: int = Field(ge=0)
    counterexample_replay_model_search_interpretations: int = Field(default=0, ge=0)
    counterexample_replay_model_search_assignment_checks: int = Field(default=0, ge=0)
    counterexample_replay_model_assignment_checks: int = Field(ge=0)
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
    *,
    context_id: str,
) -> tuple[dict[str, int] | None, HornWitnessExtractionRejection | None]:
    model = outcome.model_certificate
    if (
        outcome.status != "not_entailed_verified"
        or model is None
        or outcome.model_verification is None
        or not outcome.model_verification.valid
    ):
        return None, None

    standardized_to_source = dict(outcome.standardized_variable_bindings)
    skolem_to_standardized = dict(outcome.skolem_bindings)
    dependencies_by_skolem = dict(outcome.skolem_dependencies)
    functions_by_symbol = {item.symbol: item for item in model.functions}
    assignment: dict[str, int] = {}

    def reject(
        reason: str,
        *,
        symbol: str | None = None,
        dependencies: tuple[str, ...] = (),
        expected_arity: int | None = None,
        actual_arity: int | None = None,
    ) -> tuple[None, HornWitnessExtractionRejection]:
        return None, HornWitnessExtractionRejection(
            candidate_digest=candidate.conjecture_digest,
            context_id=context_id,
            reason=reason,
            skolem_symbol=symbol,
            dependency_variables=dependencies,
            expected_arity=expected_arity,
            actual_arity=actual_arity,
        )

    for skolem, standardized in skolem_to_standardized.items():
        source = standardized_to_source.get(standardized)
        if source is None or source not in candidate.variables:
            continue
        if skolem not in dependencies_by_skolem:
            return reject("missing_skolem_dependency_provenance", symbol=skolem)
        dependencies = dependencies_by_skolem[skolem]
        interpretation = functions_by_symbol.get(skolem)
        if interpretation is None:
            return reject(
                "missing_skolem_function_interpretation",
                symbol=skolem,
                dependencies=dependencies,
                expected_arity=len(dependencies),
            )
        if interpretation.arity != len(dependencies):
            return reject(
                "skolem_function_arity_mismatch",
                symbol=skolem,
                dependencies=dependencies,
                expected_arity=len(dependencies),
                actual_arity=interpretation.arity,
            )
        if dependencies:
            return reject(
                "dependent_skolem_function_not_supported_for_rule_witness",
                symbol=skolem,
                dependencies=dependencies,
                expected_arity=len(dependencies),
                actual_arity=interpretation.arity,
            )
        if interpretation.arity != 0 or len(interpretation.values) != 1:
            return reject(
                "invalid_zero_arity_skolem_interpretation",
                symbol=skolem,
                expected_arity=0,
                actual_arity=interpretation.arity,
            )
        value = interpretation.values[0]
        if not 0 <= value < model.domain_size:
            return reject("skolem_interpretation_value_outside_domain", symbol=skolem)
        if source in assignment and assignment[source] != value:
            return reject("conflicting_skolem_witness_assignments", symbol=skolem)
        assignment[source] = value

    if set(candidate.variables) != set(assignment):
        return reject("incomplete_original_rule_variable_assignment")
    try:
        if not all(_model_atom_value(atom, assignment, model) for atom in candidate.body_atoms):
            return reject("countermodel_does_not_satisfy_candidate_body")
        if _model_atom_value(candidate.head_atom, assignment, model):
            return reject("countermodel_does_not_falsify_candidate_head")
    except (KeyError, StopIteration, ValueError, IndexError):
        return reject("countermodel_witness_could_not_be_evaluated")
    return assignment, None


def _verified_counterexamples(
    seed: HornRuleCandidate,
    refinement_contexts: tuple[RelationPremiseContext, ...],
    *,
    max_resolution_steps: int,
    max_clauses: int,
    max_model_domain_size: int,
    max_model_interpretations: int,
    max_model_assignment_checks: int,
) -> tuple[
    tuple[tuple[str, str, dict[str, int], int, FiniteModelCertificate, int, int], ...],
    tuple[HornWitnessExtractionRejection, ...],
    tuple[int, int, int, int],
]:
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
    rejections = []
    replay_resolution_steps = 0
    replay_model_search_interpretations = 0
    replay_model_search_assignment_checks = 0
    replay_model_verification_assignment_checks = 0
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
        replay_resolution_steps += outcome.search_steps
        replay_model_search_interpretations += outcome.model_search_interpretations
        replay_model_search_assignment_checks += outcome.model_search_assignment_checks
        if outcome.model_verification is not None:
            replay_model_verification_assignment_checks += (
                outcome.model_verification.checked_assignments
            )
        if outcome.model_certificate is None:
            continue
        digest = _digest(outcome.model_certificate.model_dump(mode="json"))
        if digest != evidence.countermodel_digest:
            continue
        assignment, rejection = _counterexample_assignment(seed, outcome, context_id=context.context_id)
        if rejection is not None:
            rejections.append(rejection)
        if assignment is not None:
            witnesses.append((
                context.context_id,
                digest,
                assignment,
                outcome.model_certificate.domain_size,
                outcome.model_certificate,
                outcome.search_steps,
                outcome.model_verification.checked_assignments,
            ))
    return (
        tuple(witnesses),
        tuple(rejections),
        (
            replay_resolution_steps,
            replay_model_search_interpretations,
            replay_model_search_assignment_checks,
            replay_model_verification_assignment_checks,
        ),
    )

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

    refinement_ids = {item.context_id for item in refinement_contexts}
    blind_ids = {item.context_id for item in blind_holdout_contexts}
    selected: dict[str, HornRuleCandidate] = {}
    trace_map: dict[tuple[str, str, str], HornRefinementTrace] = {}
    verified_counterexample_witnesses = 0
    counterexample_replay_resolution_steps = 0
    counterexample_replay_model_search_interpretations = 0
    counterexample_replay_model_search_assignment_checks = 0
    counterexample_replay_model_assignment_checks = 0
    witness_extraction_rejections = []
    witnesses_by_seed: dict[str, tuple] = {}

    # Extract and verify counterexamples before constructing the two-atom
    # candidate set. Only verified refinement witnesses can expand a seed.
    for seed in counterexample_seeds:
        witnesses, rejections, replay_work = _verified_counterexamples(
            seed,
            refinement_contexts,
            max_resolution_steps=max_resolution_steps,
            max_clauses=max_clauses,
            max_model_domain_size=max_model_domain_size,
            max_model_interpretations=max_model_interpretations,
            max_model_assignment_checks=max_model_assignment_checks,
        )
        witnesses_by_seed[seed.conjecture_digest] = witnesses
        witness_extraction_rejections.extend(rejections)
        verified_counterexample_witnesses += len(witnesses)
        counterexample_replay_resolution_steps += replay_work[0]
        counterexample_replay_model_search_interpretations += replay_work[1]
        counterexample_replay_model_search_assignment_checks += replay_work[2]
        counterexample_replay_model_assignment_checks += replay_work[3]

    # Generate only one-atom extensions of refuted seeds. The added atom is
    # restricted to the seed's variables and must touch the original body.
    # Blind holdout contexts are deliberately absent from this construction.
    relation_sets = [_binary_relations(item) for item in training_contexts]
    relations = tuple(sorted(set.intersection(*relation_sets)))
    guided_shapes = set()
    guided_generation_attempts = 0
    guided_generation_structural_rejections = 0
    guided_generation_witness_atom_checks = 0
    guided_generation_witness_blocked_attempts = 0
    for seed in counterexample_seeds:
        if not witnesses_by_seed[seed.conjecture_digest]:
            continue
        seed_body = _parse_atom(seed.body_atoms[0])
        body_variables = set(seed_body[1])
        head = _parse_atom(seed.head_atom)
        for relation in relations:
            for left in seed.variables:
                for right in seed.variables:
                    guided_generation_attempts += 1
                    added = (relation, (left, right))
                    if (
                        added in (seed_body, head)
                        or not ({left, right} & body_variables)
                    ):
                        guided_generation_structural_rejections += 1
                        continue
                    added_text = f"{relation}({left},{right})"
                    blocks_witness = False
                    for (
                        _context_id,
                        _digest_value,
                        assignment,
                        _domain,
                        model,
                        _replay_steps,
                        _assignment_checks,
                    ) in witnesses_by_seed[seed.conjecture_digest]:
                        guided_generation_witness_atom_checks += 1
                        try:
                            if not _model_atom_value(
                                added_text, assignment, model
                            ):
                                blocks_witness = True
                                break
                        except (KeyError, StopIteration, ValueError, IndexError):
                            continue
                    if not blocks_witness:
                        continue
                    guided_generation_witness_blocked_attempts += 1
                    body = tuple(sorted((seed_body, added)))
                    guided_shapes.add((body, head))
    ordered_guided_shapes = tuple(sorted(guided_shapes))
    refinement_and_blind = refinement_contexts + blind_holdout_contexts
    expanded = induce_relational_horn_rules(
        training_contexts,
        refinement_and_blind,
        max_body_atoms=2,
        candidate_shapes=ordered_guided_shapes,
        **budgets,
    )

    for seed in counterexample_seeds:
        seed_atom = seed.body_atoms[0]
        witnesses = witnesses_by_seed[seed.conjecture_digest]
        if not witnesses:
            continue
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
            for (
                context_id,
                countermodel_digest,
                assignment,
                domain_size,
                _model,
                _replay_steps,
                _assignment_checks,
            ) in blocking_witnesses:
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
        "guided_candidate_shapes": ordered_guided_shapes,
    }
    return CounterexampleGuidedHornReport(
        training_context_ids=tuple(c.context_id for c in training_contexts),
        refinement_context_ids=tuple(c.context_id for c in refinement_contexts),
        blind_holdout_context_ids=tuple(c.context_id for c in blind_holdout_contexts),
        seed_candidates_examined=seeds.examined_candidates,
        seed_candidate_atom_templates=seeds.candidate_atom_templates,
        seed_candidate_body_combinations_considered=(
            seeds.candidate_body_combinations_considered
        ),
        seed_candidate_body_combinations_rejected_disconnected=(
            seeds.candidate_body_combinations_rejected_disconnected
        ),
        seed_candidate_head_pairs_considered=(
            seeds.candidate_head_pairs_considered
        ),
        seed_candidate_shapes_emitted=seeds.candidate_shapes_emitted,
        guided_generation_attempts=guided_generation_attempts,
        guided_generation_structural_rejections=guided_generation_structural_rejections,
        guided_generation_witness_atom_checks=guided_generation_witness_atom_checks,
        guided_generation_witness_blocked_attempts=guided_generation_witness_blocked_attempts,
        guided_generation_unique_shapes=len(ordered_guided_shapes),
        verified_counterexamples=verified_counterexample_witnesses,
        refinement_candidates_examined=expanded.examined_candidates,
        refined_candidates=candidates,
        refinement_traces=traces,
        witness_extraction_rejections=tuple(witness_extraction_rejections),
        blind_verified=sum(c.status == "held_out_verified" for c in candidates),
        blind_refuted=sum(c.status == "held_out_refuted" for c in candidates),
        blind_unknown=sum(c.status == "held_out_unknown" for c in candidates),
        training_entailment_checks=(
            seeds.training_entailment_checks + expanded.training_entailment_checks
        ),
        training_support_resolution_steps=(
            seeds.training_support_resolution_steps + expanded.training_support_resolution_steps
        ),
        training_support_model_search_interpretations=(
            seeds.training_support_model_search_interpretations
            + expanded.training_support_model_search_interpretations
        ),
        training_support_model_search_assignment_checks=(
            seeds.training_support_model_search_assignment_checks
            + expanded.training_support_model_search_assignment_checks
        ),
        training_support_model_verification_assignment_checks=(
            seeds.training_support_model_verification_assignment_checks
            + expanded.training_support_model_verification_assignment_checks
        ),
        training_support_clausification_expression_nodes=(
            seeds.training_support_clausification_expression_nodes
            + expanded.training_support_clausification_expression_nodes
        ),
        training_support_clausification_recursive_calls=(
            seeds.training_support_clausification_recursive_calls
            + expanded.training_support_clausification_recursive_calls
        ),
        training_support_clausification_distribution_pairs=(
            seeds.training_support_clausification_distribution_pairs
            + expanded.training_support_clausification_distribution_pairs
        ),
        training_support_clausification_normalization_calls=(
            seeds.training_support_clausification_normalization_calls
            + expanded.training_support_clausification_normalization_calls
        ),
        training_support_clausification_output_clauses=(
            seeds.training_support_clausification_output_clauses
            + expanded.training_support_clausification_output_clauses
        ),
        training_support_clausification_output_literals=(
            seeds.training_support_clausification_output_literals
            + expanded.training_support_clausification_output_literals
        ),
        training_support_binary_resolution_unification_attempts=(
            seeds.training_support_binary_resolution_unification_attempts
            + expanded.training_support_binary_resolution_unification_attempts
        ),
        training_support_subsumption_calls=(
            seeds.training_support_subsumption_calls
            + expanded.training_support_subsumption_calls
        ),
        training_support_subsumption_literal_match_attempts=(
            seeds.training_support_subsumption_literal_match_attempts
            + expanded.training_support_subsumption_literal_match_attempts
        ),
        holdout_resolution_steps=(
            seeds.holdout_resolution_steps + expanded.holdout_resolution_steps
        ),
        holdout_model_assignment_checks=(
            seeds.holdout_model_assignment_checks
            + expanded.holdout_model_assignment_checks
        ),
        counterexample_replay_resolution_steps=(
            counterexample_replay_resolution_steps
        ),
        counterexample_replay_model_search_interpretations=(
            counterexample_replay_model_search_interpretations
        ),
        counterexample_replay_model_search_assignment_checks=(
            counterexample_replay_model_search_assignment_checks
        ),
        counterexample_replay_model_assignment_checks=(
            counterexample_replay_model_assignment_checks
        ),
        experiment_digest=_digest(experiment),
    )
