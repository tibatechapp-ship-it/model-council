"""Bounded counterexample-first generation of unary implication conjectures.

This is a deliberately small discovery laboratory over an explicit typed
first-order vocabulary. It enumerates candidate implications, then classifies
each only through the existing independently checked proof/model paths.
"""
from __future__ import annotations

import hashlib
import json
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from model_council.engine.first_order_logic import (
    FirstOrderFormula,
    forall,
    predicate,
    variable,
)
from model_council.engine.first_order_resolution_search import (
    prove_first_order_entailment,
)


class ConjectureCandidateResult(BaseModel):
    """One generated implication and its independently checked disposition."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    conjecture_id: str = Field(min_length=3, max_length=180)
    antecedent_predicate: str
    consequent_predicate: str
    conjecture_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    status: Literal["proved", "refuted_by_finite_model", "unknown"]
    search_steps: int = Field(ge=0)
    proof_certificate_digest: str | None = Field(
        default=None, pattern=r"^[0-9a-f]{64}$"
    )
    countermodel_digest: str | None = Field(
        default=None, pattern=r"^[0-9a-f]{64}$"
    )
    countermodel_domain_size: int | None = Field(default=None, ge=1)
    assurance: str


class ConjectureDiscoveryReport(BaseModel):
    """Deterministic report for a bounded candidate-generation run."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    premise_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    eligible_unary_predicates: tuple[str, ...]
    ignored_non_unary_predicates: tuple[str, ...]
    generated_candidates: int = Field(ge=0)
    proved_count: int = Field(ge=0)
    refuted_count: int = Field(ge=0)
    unknown_count: int = Field(ge=0)
    candidates: tuple[ConjectureCandidateResult, ...]


def _digest(value: object) -> str:
    encoded = json.dumps(
        value, ensure_ascii=True, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _predicate_arities(
    premises: tuple[FirstOrderFormula, ...],
) -> dict[str, set[int]]:
    arities: dict[str, set[int]] = {}
    stack = list(premises)
    while stack:
        node = stack.pop()
        if node.operator == "predicate":
            assert node.predicate is not None
            arities.setdefault(node.predicate, set()).add(len(node.terms))
        stack.extend(node.operands)
    return arities


def _make_implication(antecedent: str, consequent: str) -> FirstOrderFormula:
    """Build forall x. antecedent(x) -> consequent(x)."""
    x = variable("x")
    implication = FirstOrderFormula(
        operator="implies",
        operands=(predicate(antecedent, x), predicate(consequent, x)),
    )
    return forall("x", implication)


def discover_unary_implications(
    premises: tuple[FirstOrderFormula, ...],
    *,
    max_candidates: int = 128,
    max_resolution_steps: int = 2_000,
    max_clauses: int = 1_000,
    max_model_domain_size: int = 2,
    max_model_interpretations: int = 2_000,
    max_model_assignment_checks: int = 20_000,
) -> ConjectureDiscoveryReport:
    """Generate and test every ordered unary predicate implication.

    The finite-model path can refute an implication only when it returns a
    model certificate accepted by the independent checker. Failure to find a
    model or proof remains unknown. The function does not claim novelty:
    candidates are generated from the caller's explicit predicate vocabulary.
    """
    if not premises:
        raise ValueError("At least one typed premise is required.")
    if not 1 <= max_candidates <= 4_096:
        raise ValueError("max_candidates must be between 1 and 4,096.")

    premise_payload = [item.model_dump(mode="json") for item in premises]
    premise_digest = _digest(premise_payload)
    arities = _predicate_arities(premises)
    eligible = tuple(sorted(name for name, values in arities.items() if values == {1}))
    ignored = tuple(sorted(name for name, values in arities.items() if values != {1}))
    candidate_count = len(eligible) * max(0, len(eligible) - 1)
    if candidate_count > max_candidates:
        raise ValueError(
            f"Candidate space ({candidate_count}) exceeds max_candidates ({max_candidates})."
        )

    results: list[ConjectureCandidateResult] = []
    for antecedent in eligible:
        for consequent in eligible:
            if antecedent == consequent:
                continue
            conjecture = _make_implication(antecedent, consequent)
            conjecture_digest = _digest(conjecture.model_dump(mode="json"))
            outcome = prove_first_order_entailment(
                premises,
                conjecture,
                max_resolution_steps=max_resolution_steps,
                max_clauses=max_clauses,
                max_model_domain_size=max_model_domain_size,
                max_model_interpretations=max_model_interpretations,
                max_model_assignment_checks=max_model_assignment_checks,
            )

            proof_digest = None
            model_digest = None
            model_domain_size = None
            if outcome.status == "entailed_verified":
                if outcome.certificate is not None and outcome.verification is not None and outcome.verification.valid:
                    proof_digest = _digest(outcome.certificate.model_dump(mode="json"))
                    status: Literal["proved", "refuted_by_finite_model", "unknown"] = "proved"
                    assurance = (
                        "The generated implication has an independently replayed "
                        "resolution proof certificate."
                    )
                else:
                    status = "unknown"
                    assurance = "The proof result lacked a valid independent certificate."
            elif outcome.status == "not_entailed_verified":
                if (
                    outcome.model_certificate is not None
                    and outcome.model_verification is not None
                    and outcome.model_verification.valid
                ):
                    model_digest = _digest(outcome.model_certificate.model_dump(mode="json"))
                    model_domain_size = outcome.model_certificate.domain_size
                    status = "refuted_by_finite_model"
                    assurance = (
                        "A finite countermodel satisfies all premises and falsifies "
                        "the generated implication; the independent checker accepted it."
                    )
                else:
                    status = "unknown"
                    assurance = "The countermodel result lacked valid independent verification."
            else:
                status = "unknown"
                assurance = (
                    "No verified proof or finite countermodel was produced within "
                    f"the configured bounds; solver status: {outcome.status}."
                )

            results.append(
                ConjectureCandidateResult(
                    conjecture_id=f"unary-implication:{antecedent}->{consequent}",
                    antecedent_predicate=antecedent,
                    consequent_predicate=consequent,
                    conjecture_digest=conjecture_digest,
                    status=status,
                    search_steps=outcome.search_steps,
                    proof_certificate_digest=proof_digest,
                    countermodel_digest=model_digest,
                    countermodel_domain_size=model_domain_size,
                    assurance=assurance,
                )
            )

    return ConjectureDiscoveryReport(
        premise_digest=premise_digest,
        eligible_unary_predicates=eligible,
        ignored_non_unary_predicates=ignored,
        generated_candidates=len(results),
        proved_count=sum(item.status == "proved" for item in results),
        refuted_count=sum(item.status == "refuted_by_finite_model" for item in results),
        unknown_count=sum(item.status == "unknown" for item in results),
        candidates=tuple(results),
    )
