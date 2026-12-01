"""Verified deletion-based minimization of first-order entailment support.

The result is a sufficient premise subset with an independently replayed
proof. Deletion minimality is claimed only when every retained premise has an
independently checked finite countermodel after its removal.
"""
from __future__ import annotations

import hashlib
import json

from pydantic import BaseModel, ConfigDict, Field

from model_council.engine.first_order_logic import FirstOrderFormula
from model_council.engine.first_order_resolution_search import (
    prove_first_order_entailment,
)


class PremiseRemovalWitness(BaseModel):
    """Evidence that one premise cannot be removed from the reported support."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    premise_index: int = Field(ge=0)
    countermodel_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    domain_size: int = Field(ge=1)


class EntailmentSupportReport(BaseModel):
    """Auditable sufficient support and conservative minimality assessment."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    status: str
    minimality_status: str
    original_premise_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    conclusion_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    support_premise_indices: tuple[int, ...]
    support_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    proof_certificate_digest: str | None = Field(
        default=None, pattern=r"^[0-9a-f]{64}$"
    )
    removal_witnesses: tuple[PremiseRemovalWitness, ...]
    unresolved_removal_indices: tuple[int, ...]
    entailment_checks: int = Field(ge=0)
    resolution_steps: int = Field(default=0, ge=0)
    model_search_interpretations: int = Field(default=0, ge=0)
    model_search_assignment_checks: int = Field(default=0, ge=0)
    model_verification_assignment_checks: int = Field(default=0, ge=0)
    clausification_expression_nodes: int = Field(default=0, ge=0)
    clausification_recursive_calls: int = Field(default=0, ge=0)
    clausification_distribution_pairs: int = Field(default=0, ge=0)
    clausification_normalization_calls: int = Field(default=0, ge=0)
    clausification_output_clauses: int = Field(default=0, ge=0)
    clausification_output_literals: int = Field(default=0, ge=0)
    binary_resolution_unification_attempts: int = Field(default=0, ge=0)
    subsumption_calls: int = Field(default=0, ge=0)
    subsumption_literal_match_attempts: int = Field(default=0, ge=0)
    assurance: str


def _digest(value: object) -> str:
    encoded = json.dumps(
        value, ensure_ascii=True, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _formula_digest(formula: FirstOrderFormula) -> str:
    return _digest(formula.model_dump(mode="json"))


def minimize_entailment_support(
    premises: tuple[FirstOrderFormula, ...],
    conclusion: FirstOrderFormula,
    *,
    max_entailment_checks: int = 128,
    max_resolution_steps: int = 2_000,
    max_clauses: int = 1_000,
    max_model_domain_size: int = 2,
    max_model_interpretations: int = 2_000,
    max_model_assignment_checks: int = 20_000,
) -> EntailmentSupportReport:
    """Find a deletion-minimal verified support, or report uncertainty.

    The algorithm is deterministic and greedy. It does not claim a globally
    minimum-cardinality support. A premise is removed only after a verified
    proof from the smaller set. A retained premise is certified necessary
    only when its removal yields an independently checked finite countermodel.
    """
    if not isinstance(conclusion, FirstOrderFormula):
        raise TypeError("conclusion must be a FirstOrderFormula.")
    if any(not isinstance(item, FirstOrderFormula) for item in premises):
        raise TypeError("Every premise must be a FirstOrderFormula.")
    if not 1 <= max_entailment_checks <= 512:
        raise ValueError("max_entailment_checks must be between 1 and 512.")

    original_payload = [item.model_dump(mode="json") for item in premises]
    original_digest = _digest(original_payload)
    conclusion_digest = _formula_digest(conclusion)
    active = list(range(len(premises)))
    checks = 0
    resolution_steps = 0
    model_search_interpretations = 0
    model_search_assignment_checks = 0
    model_verification_assignment_checks = 0
    clausification_expression_nodes = 0
    clausification_recursive_calls = 0
    clausification_distribution_pairs = 0
    clausification_normalization_calls = 0
    clausification_output_clauses = 0
    clausification_output_literals = 0
    binary_resolution_unification_attempts = 0
    subsumption_calls = 0
    subsumption_literal_match_attempts = 0

    def check(indices: list[int]):
        nonlocal checks, resolution_steps
        nonlocal model_search_interpretations, model_search_assignment_checks
        nonlocal model_verification_assignment_checks
        nonlocal clausification_expression_nodes, clausification_recursive_calls
        nonlocal clausification_distribution_pairs, clausification_normalization_calls
        nonlocal clausification_output_clauses, clausification_output_literals
        nonlocal binary_resolution_unification_attempts, subsumption_calls
        nonlocal subsumption_literal_match_attempts
        if checks >= max_entailment_checks:
            return None
        checks += 1
        outcome = prove_first_order_entailment(
            tuple(premises[index] for index in indices),
            conclusion,
            max_resolution_steps=max_resolution_steps,
            max_clauses=max_clauses,
            max_model_domain_size=max_model_domain_size,
            max_model_interpretations=max_model_interpretations,
            max_model_assignment_checks=max_model_assignment_checks,
        )
        resolution_steps += outcome.search_steps
        model_search_interpretations += outcome.model_search_interpretations
        model_search_assignment_checks += outcome.model_search_assignment_checks
        model_verification_assignment_checks += outcome.model_verification_assignment_checks
        clausification_expression_nodes += outcome.clausification_expression_nodes
        clausification_recursive_calls += outcome.clausification_recursive_calls
        clausification_distribution_pairs += outcome.clausification_distribution_pairs
        clausification_normalization_calls += outcome.clausification_normalization_calls
        clausification_output_clauses += outcome.clausification_output_clauses
        clausification_output_literals += outcome.clausification_output_literals
        binary_resolution_unification_attempts += outcome.binary_resolution_unification_attempts
        subsumption_calls += outcome.subsumption_calls
        subsumption_literal_match_attempts += outcome.subsumption_literal_match_attempts
        return outcome

    initial = check(active)
    if initial is None or initial.status != "entailed_verified" or (
        initial.certificate is None
        or initial.verification is None
        or not initial.verification.valid
    ):
        return EntailmentSupportReport(
            status="not_established",
            minimality_status="not_assessed",
            original_premise_digest=original_digest,
            conclusion_digest=conclusion_digest,
            support_premise_indices=tuple(active),
            support_digest=original_digest,
            proof_certificate_digest=None,
            removal_witnesses=(),
            unresolved_removal_indices=tuple(active),
            entailment_checks=checks,
            resolution_steps=resolution_steps,
            model_search_interpretations=model_search_interpretations,
            model_search_assignment_checks=model_search_assignment_checks,
            model_verification_assignment_checks=model_verification_assignment_checks,
            clausification_expression_nodes=clausification_expression_nodes,
            clausification_recursive_calls=clausification_recursive_calls,
            clausification_distribution_pairs=clausification_distribution_pairs,
            clausification_normalization_calls=clausification_normalization_calls,
            clausification_output_clauses=clausification_output_clauses,
            clausification_output_literals=clausification_output_literals,
            binary_resolution_unification_attempts=binary_resolution_unification_attempts,
            subsumption_calls=subsumption_calls,
            subsumption_literal_match_attempts=subsumption_literal_match_attempts,
            assurance=(
                "The original premise set did not yield an independently "
                "replayed proof within the configured budget. No support "
                "claim is made."
            ),
        )

    proof_digest = _digest(initial.certificate.model_dump(mode="json"))
    witnesses: dict[int, PremiseRemovalWitness] = {}
    unresolved: set[int] = set()

    for premise_index in tuple(active):
        if premise_index not in active:
            continue
        reduced = [index for index in active if index != premise_index]
        outcome = check(reduced)
        if outcome is None:
            unresolved.add(premise_index)
            continue

        if (
            outcome.status == "entailed_verified"
            and outcome.certificate is not None
            and outcome.verification is not None
            and outcome.verification.valid
        ):
            active = reduced
            proof_digest = _digest(outcome.certificate.model_dump(mode="json"))
            continue

        if (
            outcome.status == "not_entailed_verified"
            and outcome.model_certificate is not None
            and outcome.model_verification is not None
            and outcome.model_verification.valid
        ):
            witnesses[premise_index] = PremiseRemovalWitness(
                premise_index=premise_index,
                countermodel_digest=_digest(
                    outcome.model_certificate.model_dump(mode="json")
                ),
                domain_size=outcome.model_certificate.domain_size,
            )
        else:
            unresolved.add(premise_index)

    support_payload = [
        premises[index].model_dump(mode="json") for index in active
    ]
    complete_minimality = (
        len(witnesses) == len(active) and not unresolved
    )
    return EntailmentSupportReport(
        status="sufficient_verified",
        minimality_status=(
            "deletion_minimal_verified"
            if complete_minimality
            else "minimality_unconfirmed"
        ),
        original_premise_digest=original_digest,
        conclusion_digest=conclusion_digest,
        support_premise_indices=tuple(active),
        support_digest=_digest(support_payload),
        proof_certificate_digest=proof_digest,
        removal_witnesses=tuple(
            witnesses[index] for index in sorted(witnesses)
        ),
        unresolved_removal_indices=tuple(sorted(unresolved)),
        entailment_checks=checks,
        resolution_steps=resolution_steps,
        model_search_interpretations=model_search_interpretations,
        model_search_assignment_checks=model_search_assignment_checks,
        model_verification_assignment_checks=model_verification_assignment_checks,
        clausification_expression_nodes=clausification_expression_nodes,
        clausification_recursive_calls=clausification_recursive_calls,
        clausification_distribution_pairs=clausification_distribution_pairs,
        clausification_normalization_calls=clausification_normalization_calls,
        clausification_output_clauses=clausification_output_clauses,
        clausification_output_literals=clausification_output_literals,
        binary_resolution_unification_attempts=binary_resolution_unification_attempts,
        subsumption_calls=subsumption_calls,
        subsumption_literal_match_attempts=subsumption_literal_match_attempts,
        assurance=(
            "The reported subset has an independently replayed proof. "
            "Deletion minimality is certified only when every one-premise "
            "removal has an independently checked finite countermodel. "
            "This greedy procedure does not claim minimum cardinality."
        ),
    )
