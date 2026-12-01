"""Bounded discovery of binary-relation composition rules.

Candidates have the form forall x,y,z. R(x,y) and S(y,z) -> T(x,z).
Every disposition requires an independently replayed proof or a checked
finite countermodel; bounded search failure remains unknown.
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


class BinaryCompositionCandidate(BaseModel):
    """One relation-composition conjecture and its checked disposition."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    conjecture_id: str = Field(min_length=3, max_length=180)
    left_relation: str
    right_relation: str
    result_relation: str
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


class BinaryCompositionDiscoveryReport(BaseModel):
    """Bounded deterministic report over an explicit binary signature."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    premise_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    eligible_binary_relations: tuple[str, ...]
    ignored_non_binary_relations: tuple[str, ...]
    generated_candidates: int = Field(ge=0)
    proved_count: int = Field(ge=0)
    refuted_count: int = Field(ge=0)
    unknown_count: int = Field(ge=0)
    candidates: tuple[BinaryCompositionCandidate, ...]


def _digest(value: object) -> str:
    encoded = json.dumps(
        value, ensure_ascii=True, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _candidate_id(
    left_relation: str, right_relation: str, result_relation: str
) -> str:
    """Return an unambiguous stable ID independent of predicate punctuation."""
    return "binary-composition:" + _digest(
        [left_relation, right_relation, result_relation]
    )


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


def _make_composition(
    left_relation: str,
    right_relation: str,
    result_relation: str,
) -> FirstOrderFormula:
    """Build forall x,y,z. L(x,y) and R(y,z) -> T(x,z)."""
    x, y, z = variable("x"), variable("y"), variable("z")
    antecedent = FirstOrderFormula(
        operator="and",
        operands=(
            predicate(left_relation, x, y),
            predicate(right_relation, y, z),
        ),
    )
    implication = FirstOrderFormula(
        operator="implies",
        operands=(antecedent, predicate(result_relation, x, z)),
    )
    return forall("x", forall("y", forall("z", implication)))


def discover_binary_relation_compositions(
    premises: tuple[FirstOrderFormula, ...],
    *,
    max_candidates: int = 256,
    max_resolution_steps: int = 2_000,
    max_clauses: int = 1_000,
    max_model_domain_size: int = 2,
    max_model_interpretations: int = 2_000,
    max_model_assignment_checks: int = 20_000,
) -> BinaryCompositionDiscoveryReport:
    """Enumerate ordered binary relation compositions under explicit budgets."""
    if not premises:
        raise ValueError("At least one typed premise is required.")
    if not 1 <= max_candidates <= 4_096:
        raise ValueError("max_candidates must be between 1 and 4,096.")

    premise_digest = _digest(
        [item.model_dump(mode="json") for item in premises]
    )
    arities = _predicate_arities(premises)
    eligible = tuple(
        sorted(name for name, values in arities.items() if values == {2})
    )
    ignored = tuple(
        sorted(name for name, values in arities.items() if values != {2})
    )
    candidate_count = len(eligible) ** 3
    if candidate_count > max_candidates:
        raise ValueError(
            f"Candidate space ({candidate_count}) exceeds "
            f"max_candidates ({max_candidates})."
        )

    results: list[BinaryCompositionCandidate] = []
    for left_relation in eligible:
        for right_relation in eligible:
            for result_relation in eligible:
                conjecture = _make_composition(
                    left_relation, right_relation, result_relation
                )
                conjecture_digest = _digest(
                    conjecture.model_dump(mode="json")
                )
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
                        proof_digest = _digest(
                            outcome.certificate.model_dump(mode="json")
                        )
                        status: Literal[
                            "proved", "refuted_by_finite_model", "unknown"
                        ] = "proved"
                        assurance = (
                            "The composition rule has an independently "
                            "replayed first-order resolution proof."
                        )
                    else:
                        status = "unknown"
                        assurance = (
                            "The proof result lacked a valid independent "
                            "certificate."
                        )
                elif outcome.status == "not_entailed_verified":
                    if (
                        outcome.model_certificate is not None
                        and outcome.model_verification is not None
                        and outcome.model_verification.valid
                    ):
                        model_digest = _digest(
                            outcome.model_certificate.model_dump(mode="json")
                        )
                        model_domain_size = (
                            outcome.model_certificate.domain_size
                        )
                        status = "refuted_by_finite_model"
                        assurance = (
                            "A finite countermodel satisfies all premises "
                            "and falsifies this composition rule; independent "
                            "model checking accepted it."
                        )
                    else:
                        status = "unknown"
                        assurance = (
                            "The countermodel result lacked valid independent "
                            "verification."
                        )
                else:
                    status = "unknown"
                    assurance = (
                        "No verified proof or finite countermodel was produced "
                        "within the configured bounds; solver status: "
                        f"{outcome.status}."
                    )

                results.append(
                    BinaryCompositionCandidate(
                        conjecture_id=_candidate_id(
                            left_relation, right_relation, result_relation
                        ),
                        left_relation=left_relation,
                        right_relation=right_relation,
                        result_relation=result_relation,
                        conjecture_digest=conjecture_digest,
                        status=status,
                        search_steps=outcome.search_steps,
                        proof_certificate_digest=proof_digest,
                        countermodel_digest=model_digest,
                        countermodel_domain_size=model_domain_size,
                        assurance=assurance,
                    )
                )

    return BinaryCompositionDiscoveryReport(
        premise_digest=premise_digest,
        eligible_binary_relations=eligible,
        ignored_non_binary_relations=ignored,
        generated_candidates=len(results),
        proved_count=sum(item.status == "proved" for item in results),
        refuted_count=sum(
            item.status == "refuted_by_finite_model" for item in results
        ),
        unknown_count=sum(item.status == "unknown" for item in results),
        candidates=tuple(results),
    )
