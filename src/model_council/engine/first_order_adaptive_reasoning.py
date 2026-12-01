"""Deterministic, budgeted portfolio control for first-order entailment.

This controller does not claim to learn new inference rules. It allocates one
explicit resolution-step budget across two existing selection policies and
switches to the second policy only when the first remains inconclusive.
Every positive result still passes the existing independent certificate replay.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from model_council.engine.first_order_logic import FirstOrderFormula
from model_council.engine.first_order_resolution_search import (
    FirstOrderEntailmentResult,
    prove_first_order_entailment,
)


class AdaptiveSearchAttempt(BaseModel):
    """Auditable summary of one bounded search lane."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    strategy: Literal["weighted", "fifo"]
    status: str
    search_steps: int = Field(ge=0)
    assurance: str


class AdaptiveEntailmentResult(BaseModel):
    """Outcome and trace for the deterministic two-policy search portfolio."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    status: Literal[
        "entailed_verified",
        "no_refutation_found",
        "unknown",
        "certificate_rejected",
        "clausification_budget_exceeded",
        "not_entailed_verified",
        "model_certificate_rejected",
    ]
    result: FirstOrderEntailmentResult
    attempts: tuple[AdaptiveSearchAttempt, ...]
    total_search_steps: int = Field(ge=0)
    strategy_switches: int = Field(ge=0)
    assurance: str


def prove_first_order_entailment_adaptive(
    premises: tuple[FirstOrderFormula, ...],
    conclusion: FirstOrderFormula,
    *,
    max_resolution_steps: int = 10_000,
    max_clauses: int = 5_000,
    max_term_depth: int = 12,
    max_literals_per_clause: int = 64,
    max_cnf_clauses: int = 10_000,
    max_cnf_literals: int = 100_000,
    max_model_domain_size: int = 2,
    max_model_interpretations: int = 20_000,
    max_model_assignment_checks: int = 100_000,
) -> AdaptiveEntailmentResult:
    """Try weighted search, then spend the remaining step budget on FIFO.

    The resolution-step budget is divided before execution, so the sum of
    generated search steps cannot exceed the caller's total. An independently
    verified proof or finite countermodel ends the portfolio immediately.
    An inconclusive first lane triggers the second lane. Model-search limits
    apply independently to each lane and are reported as such by the result;
    this controller is a bounded portfolio, not a shared-state/resumable search.
    """
    if not 2 <= max_resolution_steps <= 50_000:
        raise ValueError("max_resolution_steps must be between 2 and 50,000.")
    if not 2 <= max_clauses <= 20_000:
        raise ValueError("max_clauses must be between 2 and 20,000.")

    weighted_steps = (max_resolution_steps + 1) // 2
    fifo_steps = max_resolution_steps - weighted_steps
    weighted_clauses = (max_clauses + 1) // 2
    fifo_clauses = max_clauses - weighted_clauses

    common = {
        "max_term_depth": max_term_depth,
        "max_literals_per_clause": max_literals_per_clause,
        "max_cnf_clauses": max_cnf_clauses,
        "max_cnf_literals": max_cnf_literals,
        "max_model_domain_size": max_model_domain_size,
        "max_model_interpretations": max_model_interpretations,
        "max_model_assignment_checks": max_model_assignment_checks,
    }
    first = prove_first_order_entailment(
        premises,
        conclusion,
        max_resolution_steps=weighted_steps,
        max_clauses=weighted_clauses,
        given_clause_strategy="weighted",
        **common,
    )
    attempts = [
        AdaptiveSearchAttempt(
            strategy="weighted",
            status=first.status,
            search_steps=first.search_steps,
            assurance=first.assurance,
        )
    ]

    terminal = {
        "entailed_verified",
        "not_entailed_verified",
        "certificate_rejected",
        "model_certificate_rejected",
        "clausification_budget_exceeded",
    }
    if first.status in terminal:
        return AdaptiveEntailmentResult(
            status=first.status,
            result=first,
            attempts=tuple(attempts),
            total_search_steps=first.search_steps,
            strategy_switches=0,
            assurance="The first lane produced a terminal, independently checked outcome.",
        )

    second = prove_first_order_entailment(
        premises,
        conclusion,
        max_resolution_steps=fifo_steps,
        max_clauses=fifo_clauses,
        given_clause_strategy="fifo",
        **common,
    )
    attempts.append(
        AdaptiveSearchAttempt(
            strategy="fifo",
            status=second.status,
            search_steps=second.search_steps,
            assurance=second.assurance,
        )
    )

    # A checked proof or countermodel is decisive. Otherwise preserve
    # uncertainty if either lane hit a resource bound.
    if second.status in terminal:
        final = second
    elif "unknown" in {first.status, second.status}:
        final = second.model_copy(
            update={
                "status": "unknown",
                "assurance": (
                    "At least one portfolio lane exhausted a resource bound; "
                    "the combined search is inconclusive. "
                    + second.assurance
                ),
            }
        )
    else:
        final = second

    return AdaptiveEntailmentResult(
        status=final.status,
        result=final,
        attempts=tuple(attempts),
        total_search_steps=sum(item.search_steps for item in attempts),
        strategy_switches=1,
        assurance=(
            "Weighted search was inconclusive, so the remaining allocated "
            "resolution-step budget was assigned to FIFO. "
            "Only independently checked certificates or models are decisive."
        ),
    )
