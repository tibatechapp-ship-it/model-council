"""Bounded induction of relational Horn rules from explicit signatures.

Unlike a fixed list of relation laws, this module enumerates connected Horn
clause shapes over the supplied binary-predicate vocabulary. Candidate shape,
variable sharing, and predicate placement are generated compositionally.
Every accepted result requires independent proof replay; every refutation
requires an independently verified finite countermodel.
"""
from __future__ import annotations

import hashlib
import itertools
import json
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from model_council.engine.first_order_cross_context_generalization import (
    HoldoutEvidence,
    RelationPremiseContext,
    _binary_relations,
    _validate_contexts,
)
from model_council.engine.first_order_logic import (
    FirstOrderFormula,
    forall,
    predicate,
    variable,
)
from model_council.engine.first_order_resolution_search import (
    prove_first_order_entailment,
)
from model_council.engine.first_order_support_minimization import (
    minimize_entailment_support,
)


class HornTrainingSupport(BaseModel):
    """Independently proved support for a candidate in one training context."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    context_id: str
    support_indices: tuple[int, ...]
    support_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    proof_certificate_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    minimality_status: str
    entailment_checks: int = Field(ge=0)


class HornRuleCandidate(BaseModel):
    """A generated relational Horn rule and its training/holdout evidence."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    rule_id: str
    body_atoms: tuple[str, ...]
    head_atom: str
    variables: tuple[str, ...]
    conjecture_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    training_supports: tuple[HornTrainingSupport, ...]
    holdout_evidence: tuple[HoldoutEvidence, ...]
    status: Literal["held_out_verified", "held_out_refuted", "held_out_unknown"]
    assurance: str


class HornRuleInductionReport(BaseModel):
    """Auditable bounded Horn-rule induction experiment."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    training_context_ids: tuple[str, ...]
    holdout_context_ids: tuple[str, ...]
    relation_signature: tuple[str, ...]
    variable_pool: tuple[str, ...]
    max_body_atoms: int
    candidate_space_size: int = Field(ge=0)
    examined_candidates: int = Field(ge=0)
    rejected_by_training_evidence: int = Field(ge=0)
    generated_candidates: int = Field(ge=0)
    proved_on_holdout: int = Field(ge=0)
    refuted_on_holdout: int = Field(ge=0)
    unknown_on_holdout: int = Field(ge=0)
    candidate_atom_templates: int = Field(default=0, ge=0)
    candidate_body_combinations_considered: int = Field(default=0, ge=0)
    candidate_body_combinations_rejected_disconnected: int = Field(default=0, ge=0)
    candidate_head_pairs_considered: int = Field(default=0, ge=0)
    candidate_shapes_emitted: int = Field(default=0, ge=0)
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
    candidates: tuple[HornRuleCandidate, ...]
    experiment_digest: str = Field(pattern=r"^[0-9a-f]{64}$")


def _digest(value: object) -> str:
    encoded = json.dumps(
        value, ensure_ascii=True, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _atom_text(atom: tuple[str, tuple[str, ...]]) -> str:
    relation, arguments = atom
    return f"{relation}({','.join(arguments)})"


def _candidate_relations(
    body: tuple[tuple[str, tuple[str, ...]], ...],
    head: tuple[str, tuple[str, ...]],
) -> set[str]:
    return {relation for relation, _ in body + (head,)}


def _build_rule(
    body: tuple[tuple[str, tuple[str, ...]], ...],
    head: tuple[str, tuple[str, ...]],
) -> tuple[FirstOrderFormula, tuple[str, ...]]:
    atoms = [
        predicate(relation, *(variable(name) for name in arguments))
        for relation, arguments in body
    ]
    head_formula = predicate(
        head[0], *(variable(name) for name in head[1])
    )
    antecedent = atoms[0] if len(atoms) == 1 else FirstOrderFormula(
        operator="and", operands=tuple(atoms)
    )
    formula = FirstOrderFormula(
        operator="implies", operands=(antecedent, head_formula)
    )
    names = tuple(sorted({
        name
        for relation, arguments in body + (head,)
        for name in arguments
    }))
    for name in reversed(names):
        formula = forall(name, formula)
    return formula, names


def _candidate_rules(
    relations: tuple[str, ...],
    variable_pool: tuple[str, ...],
    max_body_atoms: int,
    metrics: dict[str, int] | None = None,
):
    atoms = tuple(
        (relation, arguments)
        for relation in relations
        for arguments in itertools.product(variable_pool, repeat=2)
    )
    if metrics is not None:
        metrics["candidate_atom_templates"] = len(atoms)
    for body_size in range(1, max_body_atoms + 1):
        for body in itertools.combinations(atoms, body_size):
            if metrics is not None:
                metrics["candidate_body_combinations_considered"] += 1
            if body_size == 2 and not (
                set(body[0][1]) & set(body[1][1])
            ):
                if metrics is not None:
                    metrics["candidate_body_combinations_rejected_disconnected"] += 1
                continue
            body_variables = set().union(*(set(item[1]) for item in body))
            for head in atoms:
                if metrics is not None:
                    metrics["candidate_head_pairs_considered"] += 1
                if not (body_variables & set(head[1])):
                    continue
                if head in body:
                    continue
                if metrics is not None:
                    metrics["candidate_shapes_emitted"] += 1
                yield body, head


def generate_relational_horn_candidate_shapes(
    training_contexts: tuple[RelationPremiseContext, ...],
    *,
    variable_pool: tuple[str, ...] = ("x", "y", "z"),
    max_body_atoms: int = 2,
    max_candidates: int = 4_096,
) -> tuple[
    tuple[
        tuple[tuple[str, tuple[str, ...]], ...],
        tuple[str, tuple[str, ...]],
    ],
    ...,
]:
    """Generate the bounded candidate grammar using training contexts only.

    This API deliberately accepts no holdout argument: evaluation data cannot
    influence the generated candidate identities, order, or count.
    """
    _validate_contexts(training_contexts, "training")
    if not 1 <= max_body_atoms <= 2:
        raise ValueError("max_body_atoms must be 1 or 2.")
    if not 1 <= len(variable_pool) <= 3:
        raise ValueError("variable_pool must contain one to three variables.")
    if len(set(variable_pool)) != len(variable_pool) or any(
        not name.isidentifier() for name in variable_pool
    ):
        raise ValueError("variable_pool must contain unique identifier names.")
    if not 1 <= max_candidates <= 100_000:
        raise ValueError("max_candidates must be between 1 and 100,000.")

    signature_sets = [_binary_relations(item) for item in training_contexts]
    relations = tuple(sorted(set.intersection(*signature_sets)))
    candidates = []
    for candidate in _candidate_rules(
        relations, variable_pool, max_body_atoms
    ):
        candidates.append(candidate)
        if len(candidates) > max_candidates:
            raise ValueError(
                f"Candidate space exceeds max_candidates ({max_candidates})."
            )
    return tuple(candidates)


def induce_relational_horn_rules(
    training_contexts: tuple[RelationPremiseContext, ...],
    holdout_contexts: tuple[RelationPremiseContext, ...],
    *,
    variable_pool: tuple[str, ...] = ("x", "y", "z"),
    max_body_atoms: int = 2,
    min_training_contexts: int = 2,
    max_candidates: int = 4_096,
    max_entailment_checks: int = 128,
    max_resolution_steps: int = 2_000,
    max_clauses: int = 1_000,
    max_model_domain_size: int = 2,
    max_model_interpretations: int = 2_000,
    max_model_assignment_checks: int = 20_000,
    candidate_shapes: tuple[
        tuple[
            tuple[tuple[str, tuple[str, ...]], ...],
            tuple[str, tuple[str, ...]],
        ],
        ...,
    ] | None = None,
) -> HornRuleInductionReport:
    """Induce connected one/two-atom Horn rules and evaluate held-out contexts.

    The candidate grammar is generated from the training-only intersection of
    binary predicate signatures. Body atoms may use arbitrary ordered variable
    pairs from the declared pool; a two-atom body must be variable-connected,
    and the head must share at least one body variable. This searches beyond
    reflexivity/symmetry/transitivity/composition templates but is not
    unrestricted first-order induction.
    """
    _validate_contexts(training_contexts, "training")
    _validate_contexts(holdout_contexts, "holdout")
    identifiers = [
        item.context_id for item in training_contexts + holdout_contexts
    ]
    if len(set(identifiers)) != len(identifiers):
        raise ValueError("Training and holdout context IDs must be globally unique.")
    if not 1 <= min_training_contexts <= len(training_contexts):
        raise ValueError("min_training_contexts must fit the training context count.")
    generation_metrics = {
        "candidate_atom_templates": 0,
        "candidate_body_combinations_considered": 0,
        "candidate_body_combinations_rejected_disconnected": 0,
        "candidate_head_pairs_considered": 0,
        "candidate_shapes_emitted": 0,
    }
    if candidate_shapes is None:
        _validate_contexts(training_contexts, "training")
        if not 1 <= max_body_atoms <= 2:
            raise ValueError("max_body_atoms must be 1 or 2.")
        if not 1 <= len(variable_pool) <= 3:
            raise ValueError("variable_pool must contain one to three variables.")
        if len(set(variable_pool)) != len(variable_pool) or any(
            not name.isidentifier() for name in variable_pool
        ):
            raise ValueError("variable_pool must contain unique identifier names.")
        if not 1 <= max_candidates <= 100_000:
            raise ValueError("max_candidates must be between 1 and 100,000.")
        signature_sets = [_binary_relations(item) for item in training_contexts]
        generated = []
        for candidate in _candidate_rules(
            tuple(sorted(set.intersection(*signature_sets))),
            variable_pool,
            max_body_atoms,
            generation_metrics,
        ):
            generated.append(candidate)
            if len(generated) > max_candidates:
                raise ValueError(
                    f"Candidate space exceeds max_candidates ({max_candidates})."
                )
        candidates = tuple(generated)
    else:
        if len(candidate_shapes) > max_candidates:
            raise ValueError(
                f"Candidate space exceeds max_candidates ({max_candidates})."
            )
        signature_sets = [_binary_relations(item) for item in training_contexts]
        allowed_relations = set.intersection(*signature_sets)
        allowed_variables = set(variable_pool)
        if len(set(candidate_shapes)) != len(candidate_shapes):
            raise ValueError("candidate_shapes must not contain duplicates.")
        for body, head in candidate_shapes:
            if not 1 <= len(body) <= max_body_atoms:
                raise ValueError("candidate shape body size exceeds max_body_atoms.")
            atoms = body + (head,)
            if any(
                relation not in allowed_relations
                or len(arguments) != 2
                or not set(arguments).issubset(allowed_variables)
                for relation, arguments in atoms
            ):
                raise ValueError("candidate shape is outside the training signature.")
            if len(body) == 2 and not (set(body[0][1]) & set(body[1][1])):
                raise ValueError("candidate shape body atoms must be connected.")
            body_variables = set().union(*(set(item[1]) for item in body))
            if not body_variables.intersection(head[1]) or head in body:
                raise ValueError("candidate shape head must share a body variable.")
        candidates = candidate_shapes
    relations = tuple(sorted(set.intersection(
        *[_binary_relations(item) for item in training_contexts]
    )))
    candidate_space_size = len(candidates)

    accepted: list[HornRuleCandidate] = []
    training_entailment_checks = 0
    training_support_resolution_steps = 0
    training_support_model_search_interpretations = 0
    training_support_model_search_assignment_checks = 0
    training_support_model_verification_assignment_checks = 0
    training_support_clausification_expression_nodes = 0
    training_support_clausification_recursive_calls = 0
    training_support_clausification_distribution_pairs = 0
    training_support_clausification_normalization_calls = 0
    training_support_clausification_output_clauses = 0
    training_support_clausification_output_literals = 0
    training_support_binary_resolution_unification_attempts = 0
    training_support_subsumption_calls = 0
    training_support_subsumption_literal_match_attempts = 0
    holdout_resolution_steps = 0
    holdout_model_assignment_checks = 0
    for body, head in candidates:
        conjecture, used_variables = _build_rule(body, head)
        conjecture_digest = _digest(conjecture.model_dump(mode="json"))
        supports: list[HornTrainingSupport] = []
        for context in training_contexts:
            report = minimize_entailment_support(
                context.premises,
                conjecture,
                max_entailment_checks=max_entailment_checks,
                max_resolution_steps=max_resolution_steps,
                max_clauses=max_clauses,
                max_model_domain_size=max_model_domain_size,
                max_model_interpretations=max_model_interpretations,
                max_model_assignment_checks=max_model_assignment_checks,
            )
            training_entailment_checks += report.entailment_checks
            training_support_resolution_steps += report.resolution_steps
            training_support_model_search_interpretations += report.model_search_interpretations
            training_support_model_search_assignment_checks += report.model_search_assignment_checks
            training_support_model_verification_assignment_checks += report.model_verification_assignment_checks
            training_support_clausification_expression_nodes += report.clausification_expression_nodes
            training_support_clausification_recursive_calls += report.clausification_recursive_calls
            training_support_clausification_distribution_pairs += report.clausification_distribution_pairs
            training_support_clausification_normalization_calls += report.clausification_normalization_calls
            training_support_clausification_output_clauses += report.clausification_output_clauses
            training_support_clausification_output_literals += report.clausification_output_literals
            training_support_binary_resolution_unification_attempts += report.binary_resolution_unification_attempts
            training_support_subsumption_calls += report.subsumption_calls
            training_support_subsumption_literal_match_attempts += report.subsumption_literal_match_attempts
            if (
                report.status == "sufficient_verified"
                and report.proof_certificate_digest is not None
            ):
                supports.append(
                    HornTrainingSupport(
                        context_id=context.context_id,
                        support_indices=report.support_premise_indices,
                        support_digest=report.support_digest,
                        proof_certificate_digest=report.proof_certificate_digest,
                        minimality_status=report.minimality_status,
                        entailment_checks=report.entailment_checks,
                    )
                )
        if len(supports) < min_training_contexts:
            continue

        holdout_results: list[HoldoutEvidence] = []
        for context in holdout_contexts:
            required_relations = _candidate_relations(body, head)
            if not required_relations.issubset(_binary_relations(context)):
                holdout_results.append(
                    HoldoutEvidence(
                        context_id=context.context_id,
                        status="unknown",
                        search_steps=0,
                        assurance=(
                            "The training signature is not fully available as "
                            "binary predicates in this holdout context."
                        ),
                    )
                )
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
            holdout_resolution_steps += outcome.search_steps
            if outcome.model_verification is not None:
                holdout_model_assignment_checks += (
                    outcome.model_verification.checked_assignments
                )
            if (
                outcome.status == "entailed_verified"
                and outcome.certificate is not None
                and outcome.verification is not None
                and outcome.verification.valid
            ):
                holdout_results.append(
                    HoldoutEvidence(
                        context_id=context.context_id,
                        status="proved",
                        proof_certificate_digest=_digest(
                            outcome.certificate.model_dump(mode="json")
                        ),
                        search_steps=outcome.search_steps,
                        assurance=(
                            "Independent proof replay accepted on a holdout "
                            "context excluded from candidate generation."
                        ),
                    )
                )
            elif (
                outcome.status == "not_entailed_verified"
                and outcome.model_certificate is not None
                and outcome.model_verification is not None
                and outcome.model_verification.valid
            ):
                holdout_results.append(
                    HoldoutEvidence(
                        context_id=context.context_id,
                        status="refuted_by_finite_model",
                        countermodel_digest=_digest(
                            outcome.model_certificate.model_dump(mode="json")
                        ),
                        search_steps=outcome.search_steps,
                        assurance=(
                            "An independently verified finite countermodel "
                            "refutes this rule in the holdout context."
                        ),
                    )
                )
            else:
                holdout_results.append(
                    HoldoutEvidence(
                        context_id=context.context_id,
                        status="unknown",
                        search_steps=outcome.search_steps,
                        assurance=(
                            "No verified proof or finite countermodel was "
                            f"obtained; solver status: {outcome.status}."
                        ),
                    )
                )

        if any(
            item.status == "refuted_by_finite_model"
            for item in holdout_results
        ):
            status = "held_out_refuted"
            assurance = (
                "At least one holdout context contains a verified "
                "countermodel; the candidate is not universal across "
                "the supplied contexts."
            )
        elif holdout_results and all(
            item.status == "proved" for item in holdout_results
        ):
            status = "held_out_verified"
            assurance = (
                "Every supplied holdout context has an independently "
                "replayed proof. This is finite-suite evidence only."
            )
        else:
            status = "held_out_unknown"
            assurance = (
                "The holdout suite did not establish the rule in every "
                "context; unknown is not counted as support."
            )

        accepted.append(
            HornRuleCandidate(
                rule_id="horn-rule:" + conjecture_digest,
                body_atoms=tuple(_atom_text(item) for item in body),
                head_atom=_atom_text(head),
                variables=used_variables,
                conjecture_digest=conjecture_digest,
                training_supports=tuple(supports),
                holdout_evidence=tuple(holdout_results),
                status=status,
                assurance=assurance,
            )
        )

    experiment = {
        "training": [
            {
                "id": item.context_id,
                "premises": [
                    formula.model_dump(mode="json")
                    for formula in item.premises
                ],
            }
            for item in training_contexts
        ],
        "holdout": [
            {
                "id": item.context_id,
                "premises": [
                    formula.model_dump(mode="json")
                    for formula in item.premises
                ],
            }
            for item in holdout_contexts
        ],
        "variable_pool": variable_pool,
        "max_body_atoms": max_body_atoms,
        "min_training_contexts": min_training_contexts,
        "max_candidates": max_candidates,
        "max_entailment_checks": max_entailment_checks,
        "max_resolution_steps": max_resolution_steps,
        "max_clauses": max_clauses,
        "max_model_domain_size": max_model_domain_size,
        "max_model_interpretations": max_model_interpretations,
        "max_model_assignment_checks": max_model_assignment_checks,
        "candidate_shapes": candidates,
    }
    return HornRuleInductionReport(
        training_context_ids=tuple(
            item.context_id for item in training_contexts
        ),
        holdout_context_ids=tuple(
            item.context_id for item in holdout_contexts
        ),
        relation_signature=relations,
        variable_pool=variable_pool,
        max_body_atoms=max_body_atoms,
        candidate_space_size=candidate_space_size,
        examined_candidates=candidate_space_size,
        rejected_by_training_evidence=candidate_space_size - len(accepted),
        generated_candidates=len(accepted),
        proved_on_holdout=sum(
            item.status == "held_out_verified" for item in accepted
        ),
        refuted_on_holdout=sum(
            item.status == "held_out_refuted" for item in accepted
        ),
        unknown_on_holdout=sum(
            item.status == "held_out_unknown" for item in accepted
        ),
        candidate_atom_templates=generation_metrics["candidate_atom_templates"],
        candidate_body_combinations_considered=generation_metrics["candidate_body_combinations_considered"],
        candidate_body_combinations_rejected_disconnected=(
            generation_metrics["candidate_body_combinations_rejected_disconnected"]
        ),
        candidate_head_pairs_considered=generation_metrics["candidate_head_pairs_considered"],
        candidate_shapes_emitted=generation_metrics["candidate_shapes_emitted"],
        training_entailment_checks=training_entailment_checks,
        training_support_resolution_steps=training_support_resolution_steps,
        training_support_model_search_interpretations=training_support_model_search_interpretations,
        training_support_model_search_assignment_checks=training_support_model_search_assignment_checks,
        training_support_model_verification_assignment_checks=training_support_model_verification_assignment_checks,
        training_support_clausification_expression_nodes=training_support_clausification_expression_nodes,
        training_support_clausification_recursive_calls=training_support_clausification_recursive_calls,
        training_support_clausification_distribution_pairs=training_support_clausification_distribution_pairs,
        training_support_clausification_normalization_calls=training_support_clausification_normalization_calls,
        training_support_clausification_output_clauses=training_support_clausification_output_clauses,
        training_support_clausification_output_literals=training_support_clausification_output_literals,
        training_support_binary_resolution_unification_attempts=training_support_binary_resolution_unification_attempts,
        training_support_subsumption_calls=training_support_subsumption_calls,
        training_support_subsumption_literal_match_attempts=training_support_subsumption_literal_match_attempts,
        holdout_resolution_steps=holdout_resolution_steps,
        holdout_model_assignment_checks=holdout_model_assignment_checks,
        candidates=tuple(accepted),
        experiment_digest=_digest(experiment),
    )
