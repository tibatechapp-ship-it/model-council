"""Bounded induction of standard binary-relation laws from typed premises.

The engine proposes reflexivity, symmetry and transitivity laws for every
binary predicate in the supplied signature. A law is accepted only with an
independently replayed proof; a refutation requires an independently checked
finite countermodel. Search exhaustion remains unknown.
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

RelationLaw = Literal["reflexive", "symmetric", "transitive"]
LawStatus = Literal["proved", "refuted_by_finite_model", "unknown"]


class RelationLawCandidate(BaseModel):
    """One typed relation law and its independently checked disposition."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    law_id: str = Field(min_length=3, max_length=180)
    relation: str = Field(min_length=1, max_length=80)
    law: RelationLaw
    conjecture_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    status: LawStatus
    search_steps: int = Field(ge=0)
    proof_certificate_digest: str | None = Field(
        default=None, pattern=r"^[0-9a-f]{64}$"
    )
    countermodel_digest: str | None = Field(
        default=None, pattern=r"^[0-9a-f]{64}$"
    )
    countermodel_domain_size: int | None = Field(default=None, ge=1)
    assurance: str


class RelationLawDiscoveryReport(BaseModel):
    """Bounded report of candidate relation laws over an explicit signature."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    premise_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    eligible_binary_relations: tuple[str, ...]
    ignored_non_binary_relations: tuple[str, ...]
    generated_candidates: int = Field(ge=0)
    proved_count: int = Field(ge=0)
    refuted_count: int = Field(ge=0)
    unknown_count: int = Field(ge=0)
    candidates: tuple[RelationLawCandidate, ...]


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


def _make_law(relation: str, law: RelationLaw) -> FirstOrderFormula:
    """Construct a universally quantified standard binary-relation law."""
    x, y, z = variable("x"), variable("y"), variable("z")
    if law == "reflexive":
        body = predicate(relation, x, x)
        return forall("x", body)
    if law == "symmetric":
        body = FirstOrderFormula(
            operator="implies",
            operands=(predicate(relation, x, y), predicate(relation, y, x)),
        )
        return forall("x", forall("y", body))
    body = FirstOrderFormula(
        operator="implies",
        operands=(
            FirstOrderFormula(
                operator="and",
                operands=(
                    predicate(relation, x, y),
                    predicate(relation, y, z),
                ),
            ),
            predicate(relation, x, z),
        ),
    )
    return forall("x", forall("y", forall("z", body)))


def discover_binary_relation_laws(
    premises: tuple[FirstOrderFormula, ...],
    *,
    laws: tuple[RelationLaw, ...] = ("reflexive", "symmetric", "transitive"),
    max_candidates: int = 256,
    max_resolution_steps: int = 2_000,
    max_clauses: int = 1_000,
    max_model_domain_size: int = 2,
    max_model_interpretations: int = 2_000,
    max_model_assignment_checks: int = 20_000,
) -> RelationLawDiscoveryReport:
    """Generate and check standard laws for binary predicates in the premises.

    This is bounded schema induction, not unrestricted mathematical discovery.
    The vocabulary is taken only from the supplied typed premises. A positive
    claim requires an independently replayed proof; a negative claim requires
    an independently verified finite countermodel.
    """
    if not premises:
        raise ValueError("At least one typed premise is required.")
    if any(not isinstance(item, FirstOrderFormula) for item in premises):
        raise TypeError("Every premise must be a FirstOrderFormula.")
    allowed = {"reflexive", "symmetric", "transitive"}
    if not laws or len(set(laws)) != len(laws) or any(item not in allowed for item in laws):
        raise ValueError("laws must be a non-empty unique subset of supported laws.")
    if not 1 <= max_candidates <= 4_096:
        raise ValueError("max_candidates must be between 1 and 4,096.")

    premise_digest = _digest([item.model_dump(mode="json") for item in premises])
    arities = _predicate_arities(premises)
    eligible = tuple(sorted(name for name, values in arities.items() if values == {2}))
    ignored = tuple(sorted(name for name, values in arities.items() if values != {2}))
    candidate_count = len(eligible) * len(laws)
    if candidate_count > max_candidates:
        raise ValueError(
            f"Candidate space ({candidate_count}) exceeds max_candidates ({max_candidates})."
        )

    results: list[RelationLawCandidate] = []
    for relation in eligible:
        for law in laws:
            conjecture = _make_law(relation, law)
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
                if (
                    outcome.certificate is not None
                    and outcome.verification is not None
                    and outcome.verification.valid
                ):
                    status: LawStatus = "proved"
                    proof_digest = _digest(outcome.certificate.model_dump(mode="json"))
                    assurance = "An independent replay verifier accepted the first-order proof certificate."
                else:
                    status = "unknown"
                    assurance = "A proof candidate was returned without valid independent replay."
            elif outcome.status == "not_entailed_verified":
                if (
                    outcome.model_certificate is not None
                    and outcome.model_verification is not None
                    and outcome.model_verification.valid
                ):
                    status = "refuted_by_finite_model"
                    model_digest = _digest(outcome.model_certificate.model_dump(mode="json"))
                    model_domain_size = outcome.model_certificate.domain_size
                    assurance = "An independently checked finite model satisfies the premises and falsifies this law."
                else:
                    status = "unknown"
                    assurance = "A countermodel candidate was returned without valid independent verification."
            else:
                status = "unknown"
                assurance = (
                    "No verified proof or finite countermodel was found within "
                    f"the configured bounds; solver status: {outcome.status}."
                )

            results.append(
                RelationLawCandidate(
                    law_id=f"relation-law:{_digest([relation, law])}",
                    relation=relation,
                    law=law,
                    conjecture_digest=conjecture_digest,
                    status=status,
                    search_steps=outcome.search_steps,
                    proof_certificate_digest=proof_digest,
                    countermodel_digest=model_digest,
                    countermodel_domain_size=model_domain_size,
                    assurance=assurance,
                )
            )

    return RelationLawDiscoveryReport(
        premise_digest=premise_digest,
        eligible_binary_relations=eligible,
        ignored_non_binary_relations=ignored,
        generated_candidates=len(results),
        proved_count=sum(item.status == "proved" for item in results),
        refuted_count=sum(item.status == "refuted_by_finite_model" for item in results),
        unknown_count=sum(item.status == "unknown" for item in results),
        candidates=tuple(results),
    )
