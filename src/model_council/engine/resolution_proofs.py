"""Resolution refutation generation and independent certificate checking.

The generator performs bounded propositional resolution saturation. The
verifier replays only the supplied inference steps and does not trust the
generator's search trace or internal clause database.
"""
from __future__ import annotations

import hashlib
import json
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from model_council.engine.dpll_search import CNFProblem, LogicLiteral


ClauseKey = tuple[tuple[str, bool], ...]


class ResolutionStep(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    step_id: str = Field(pattern=r"^r[0-9]{6}$")
    left_parent: str = Field(min_length=2, max_length=32)
    right_parent: str = Field(min_length=2, max_length=32)
    pivot: str = Field(min_length=1, max_length=80)
    resolvent: tuple[LogicLiteral, ...] = Field(max_length=256)


class ResolutionCertificate(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    input_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    steps: tuple[ResolutionStep, ...] = Field(min_length=1, max_length=100_000)
    empty_clause_id: str = Field(min_length=2, max_length=32)


class ResolutionVerification(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    valid: bool
    checked_steps: int = Field(ge=0)
    reason: str


class ResolutionSearchResult(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    status: Literal["refutation_found", "no_refutation_found", "unknown"]
    certificate: ResolutionCertificate | None = None
    generated_steps: int = Field(ge=0)
    assurance: Literal[
        "certificate_generated_not_yet_verified",
        "resolution_saturation_exhausted_without_refutation",
        "resolution_step_budget_reached",
    ]


def _clause_key(literals: tuple[LogicLiteral, ...]) -> ClauseKey:
    return tuple(sorted((item.variable, item.negated) for item in literals))


def _problem_digest(problem: CNFProblem) -> str:
    payload = {
        "variables": list(problem.variables),
        "clauses": [
            [[item.variable, item.negated] for item in clause.literals]
            for clause in problem.clauses
        ],
    }
    encoded = json.dumps(
        payload, ensure_ascii=True, separators=(",", ":"), sort_keys=True
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _resolve(
    left: ClauseKey, right: ClauseKey, pivot: str
) -> ClauseKey | None:
    left_values = dict(left)
    right_values = dict(right)
    if pivot not in left_values or pivot not in right_values:
        return None
    if left_values[pivot] == right_values[pivot]:
        return None
    combined = {
        (name, polarity)
        for name, polarity in left
        if name != pivot
    }
    combined.update(
        (name, polarity)
        for name, polarity in right
        if name != pivot
    )
    polarities: dict[str, bool] = {}
    for name, polarity in combined:
        previous = polarities.get(name)
        if previous is not None and previous != polarity:
            return None
        polarities[name] = polarity
    return tuple(sorted(combined))


def _as_literals(key: ClauseKey) -> tuple[LogicLiteral, ...]:
    return tuple(
        LogicLiteral(variable=name, negated=polarity)
        for name, polarity in key
    )


def build_resolution_refutation(
    problem: CNFProblem, *, max_resolution_steps: int = 20_000
) -> ResolutionSearchResult:
    """Search for an empty-clause resolution refutation within a hard budget."""
    if not 1 <= max_resolution_steps <= 100_000:
        raise ValueError(
            "max_resolution_steps must be between 1 and 100,000."
        )

    clauses: list[tuple[ClauseKey, str]] = []
    known: dict[ClauseKey, str] = {}
    for index, clause in enumerate(problem.clauses):
        key = _clause_key(clause.literals)
        clause_id = f"p{index:06d}"
        if key not in known:
            known[key] = clause_id
            clauses.append((key, clause_id))

    steps: list[ResolutionStep] = []
    right_index = 0
    while right_index < len(clauses):
        right_key, right_id = clauses[right_index]
        left_index = 0
        while left_index < right_index:
            left_key, left_id = clauses[left_index]
            left_polarities = dict(left_key)
            right_polarities = dict(right_key)
            pivots = sorted(
                name
                for name in left_polarities.keys() & right_polarities.keys()
                if left_polarities[name] != right_polarities[name]
            )
            for pivot in pivots:
                resolvent = _resolve(left_key, right_key, pivot)
                if resolvent is None or resolvent in known:
                    continue
                if len(steps) >= max_resolution_steps:
                    return ResolutionSearchResult(
                        status="unknown",
                        generated_steps=len(steps),
                        assurance="resolution_step_budget_reached",
                    )
                step_id = f"r{len(steps):06d}"
                step = ResolutionStep(
                    step_id=step_id,
                    left_parent=left_id,
                    right_parent=right_id,
                    pivot=pivot,
                    resolvent=_as_literals(resolvent),
                )
                steps.append(step)
                known[resolvent] = step_id
                clauses.append((resolvent, step_id))
                if not resolvent:
                    certificate = ResolutionCertificate(
                        input_digest=_problem_digest(problem),
                        steps=tuple(steps),
                        empty_clause_id=step_id,
                    )
                    return ResolutionSearchResult(
                        status="refutation_found",
                        certificate=certificate,
                        generated_steps=len(steps),
                        assurance="certificate_generated_not_yet_verified",
                    )
            left_index += 1
        right_index += 1

    return ResolutionSearchResult(
        status="no_refutation_found",
        generated_steps=len(steps),
        assurance="resolution_saturation_exhausted_without_refutation",
    )


def verify_resolution_refutation(
    problem: CNFProblem, certificate: ResolutionCertificate
) -> ResolutionVerification:
    """Independently replay a resolution certificate against the exact CNF."""
    if certificate.input_digest != _problem_digest(problem):
        return ResolutionVerification(
            valid=False,
            checked_steps=0,
            reason="Input digest does not match the supplied CNF problem.",
        )

    known: dict[str, ClauseKey] = {
        f"p{index:06d}": _clause_key(clause.literals)
        for index, clause in enumerate(problem.clauses)
    }
    seen_steps: set[str] = set()
    for index, step in enumerate(certificate.steps):
        if step.step_id in known or step.step_id in seen_steps:
            return ResolutionVerification(
                valid=False,
                checked_steps=index,
                reason="Duplicate proof step identifier.",
            )
        left = known.get(step.left_parent)
        right = known.get(step.right_parent)
        if left is None or right is None:
            return ResolutionVerification(
                valid=False,
                checked_steps=index,
                reason="A resolution parent is missing or appears after its child.",
            )
        derived = _resolve(left, right, step.pivot)
        if derived is None:
            return ResolutionVerification(
                valid=False,
                checked_steps=index,
                reason="The cited parents do not resolve on the stated pivot.",
            )
        supplied = _clause_key(step.resolvent)
        if supplied != derived:
            return ResolutionVerification(
                valid=False,
                checked_steps=index,
                reason="Supplied resolvent does not match the resolution rule.",
            )
        known[step.step_id] = derived
        seen_steps.add(step.step_id)

    final_clause = known.get(certificate.empty_clause_id)
    if final_clause is None:
        return ResolutionVerification(
            valid=False,
            checked_steps=len(certificate.steps),
            reason="The declared empty-clause step does not exist.",
        )
    if final_clause:
        return ResolutionVerification(
            valid=False,
            checked_steps=len(certificate.steps),
            reason="The declared final clause is not empty.",
        )
    if certificate.steps[-1].step_id != certificate.empty_clause_id:
        return ResolutionVerification(
            valid=False,
            checked_steps=len(certificate.steps),
            reason="The empty clause must be the final certificate step.",
        )
    return ResolutionVerification(
        valid=True,
        checked_steps=len(certificate.steps),
        reason="Every inference was replayed and the final clause is empty.",
    )


class FormulaProofResult(BaseModel):
    """End-to-end formula entailment result with an independently checked proof."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    status: Literal[
        "entailed_verified",
        "counterexample_found",
        "unknown",
        "certificate_rejected",
    ]
    countermodel: dict[str, bool] | None = None
    certificate: ResolutionCertificate | None = None
    verification: ResolutionVerification | None = None
    search_status: Literal["sat", "unsat", "unknown"]
    assurance: Literal[
        "independent_resolution_certificate_verified",
        "countermodel_checked_against_original_formulas",
        "bounded_search_or_proof_incomplete",
        "generated_certificate_failed_independent_verification",
    ]


def prove_formula_entailment(
    premises: tuple[object, ...],
    conclusion: object,
    *,
    max_search_nodes: int = 100_000,
    max_resolution_steps: int = 20_000,
) -> FormulaProofResult:
    """Find a countermodel or produce and independently verify an entailment proof."""
    from model_council.engine.dpll_search import (
        _encode_formulas_as_cnf,
        check_formula_entailment,
    )
    from model_council.engine.mathematical_logic import LogicFormula

    if not isinstance(conclusion, LogicFormula):
        raise TypeError("conclusion must be a LogicFormula.")
    if any(not isinstance(item, LogicFormula) for item in premises):
        raise TypeError("Every premise must be a LogicFormula.")

    search_result = check_formula_entailment(
        premises, conclusion, max_search_nodes=max_search_nodes
    )
    if search_result.status == "counterexample_found":
        return FormulaProofResult(
            status="counterexample_found",
            countermodel=search_result.countermodel,
            search_status="sat",
            assurance="countermodel_checked_against_original_formulas",
        )
    if search_result.status == "unknown":
        return FormulaProofResult(
            status="unknown",
            search_status="unknown",
            assurance="bounded_search_or_proof_incomplete",
        )

    problem, _ = _encode_formulas_as_cnf(
        tuple(premises)
        + (LogicFormula(operator="not", operands=(conclusion,)),)
    )
    proof_search = build_resolution_refutation(
        problem, max_resolution_steps=max_resolution_steps
    )
    if proof_search.status != "refutation_found":
        return FormulaProofResult(
            status="unknown",
            search_status="unsat",
            assurance="bounded_search_or_proof_incomplete",
        )

    assert proof_search.certificate is not None
    verification = verify_resolution_refutation(
        problem, proof_search.certificate
    )
    if not verification.valid:
        return FormulaProofResult(
            status="certificate_rejected",
            certificate=proof_search.certificate,
            verification=verification,
            search_status="unsat",
            assurance="generated_certificate_failed_independent_verification",
        )
    return FormulaProofResult(
        status="entailed_verified",
        certificate=proof_search.certificate,
        verification=verification,
        search_status="unsat",
        assurance="independent_resolution_certificate_verified",
    )
