"""Bounded first-order resolution search with replayable proof certificates.

The search is a proof finder, not a truth oracle. Only a certificate accepted by
the independent replay verifier may produce an entailed_verified result.
Exhaustion without a refutation is not reported as satisfiability.
"""
from __future__ import annotations

import hashlib
import json
from typing import Literal as TypingLiteral

from pydantic import BaseModel, ConfigDict, Field

from model_council.engine.first_order_equality import (
    EqualityResolutionInference,
    SuperpositionInference,
    resolve_negative_equalities,
    superpose_first_order_clauses,
    verify_equality_resolution,
    verify_superposition,
)
from model_council.engine.first_order_factoring import (
    FactoringInference,
    factor_first_order_clause,
    has_first_order_factoring_opportunity,
    verify_first_order_factoring_inference,
)
from model_council.engine.first_order_logic import (
    FirstOrderFormula,
    FirstOrderLiteral,
    ResolutionInference,
    Term,
    resolve_first_order_clauses,
)
from model_council.engine.first_order_model_finder import (
    FiniteModelCertificate,
    FiniteModelVerification,
    find_finite_first_order_model,
    verify_finite_model,
)
from model_council.engine.first_order_resolution_verifier import (
    verify_first_order_resolution_inference,
)
from model_council.engine.first_order_subsumption import (
    first_order_clause_subsumes,
)

Clause = tuple[FirstOrderLiteral, ...]


class FirstOrderResolutionStep(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    step_id: str = Field(pattern=r"^f[0-9]{6}$")
    left_parent: str = Field(min_length=2, max_length=32)
    right_parent: str = Field(min_length=2, max_length=32)
    inference: (
        ResolutionInference
        | FactoringInference
        | EqualityResolutionInference
        | SuperpositionInference
    )


class FirstOrderResolutionCertificate(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    input_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    steps: tuple[FirstOrderResolutionStep, ...] = Field(max_length=50_000)
    empty_clause_id: str = Field(min_length=2, max_length=32)


class FirstOrderResolutionVerification(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    valid: bool
    checked_steps: int = Field(ge=0)
    reason: str


class FirstOrderResolutionSearchResult(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    status: TypingLiteral["refutation_found", "no_refutation_found", "unknown"]
    certificate: FirstOrderResolutionCertificate | None = None
    generated_steps: int = Field(ge=0)
    binary_resolution_unification_attempts: int = Field(default=0, ge=0)
    subsumption_calls: int = Field(default=0, ge=0)
    subsumption_literal_match_attempts: int = Field(default=0, ge=0)
    assurance: TypingLiteral[
        "certificate_generated_not_yet_verified",
        "search_exhausted_without_refutation_not_a_model",
        "resource_budget_or_term_bound_reached",
    ]


class FirstOrderEntailmentResult(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    status: TypingLiteral[
        "entailed_verified",
        "no_refutation_found",
        "unknown",
        "certificate_rejected",
        "clausification_budget_exceeded",
        "not_entailed_verified",
        "model_certificate_rejected",
    ]
    certificate: FirstOrderResolutionCertificate | None = None
    verification: FirstOrderResolutionVerification | None = None
    model_certificate: FiniteModelCertificate | None = None
    model_verification: FiniteModelVerification | None = None
    search_steps: int = Field(ge=0)
    model_search_interpretations: int = Field(default=0, ge=0)
    model_search_assignment_checks: int = Field(default=0, ge=0)
    model_verification_assignment_checks: int = Field(default=0, ge=0)
    binary_resolution_unification_attempts: int = Field(default=0, ge=0)
    subsumption_calls: int = Field(default=0, ge=0)
    subsumption_literal_match_attempts: int = Field(default=0, ge=0)
    clausification_expression_nodes: int = Field(default=0, ge=0)
    clausification_recursive_calls: int = Field(default=0, ge=0)
    clausification_distribution_pairs: int = Field(default=0, ge=0)
    clausification_normalization_calls: int = Field(default=0, ge=0)
    clausification_output_clauses: int = Field(default=0, ge=0)
    clausification_output_literals: int = Field(default=0, ge=0)
    assurance: str
    input_formula_digest: str | None = Field(
        default=None, pattern=r"^[0-9a-f]{64}$"
    )
    clauses: tuple[Clause, ...] | None = None
    standardized_variables: tuple[str, ...] = ()
    skolem_symbols: tuple[str, ...] = ()
    skolem_dependencies: tuple[tuple[str, tuple[str, ...]], ...] = ()
    standardized_variable_bindings: tuple[tuple[str, str], ...] = ()
    skolem_bindings: tuple[tuple[str, str], ...] = ()


def _term_key(term: Term) -> tuple:
    return (term.kind, term.symbol, tuple(_term_key(item) for item in term.arguments))


def _literal_key(literal: FirstOrderLiteral) -> tuple:
    return (
        literal.predicate,
        literal.negated,
        tuple(_term_key(item) for item in literal.arguments),
    )


def _clause_key(clause: Clause) -> tuple:
    return tuple(sorted(_literal_key(item) for item in clause))


def _clauses_digest(clauses: tuple[Clause, ...]) -> str:
    payload = [
        [literal.model_dump(mode="json") for literal in clause]
        for clause in clauses
    ]
    encoded = json.dumps(
        payload, ensure_ascii=True, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _term_depth(term: Term) -> int:
    if not term.arguments:
        return 0
    return 1 + max(_term_depth(item) for item in term.arguments)


def _clause_within_bounds(
    clause: Clause, *, max_term_depth: int, max_literals: int
) -> bool:
    return len(clause) <= max_literals and all(
        _term_depth(term) <= max_term_depth
        for literal in clause
        for term in literal.arguments
    )


def _is_forward_subsumed(
    candidate: Clause,
    records: list[tuple[Clause, str]],
    active_ids: set[str],
    *,
    metrics: dict[str, int] | None = None,
) -> bool:
    """Prune only when an active clause positively proves subsumption."""
    checked = 0
    for existing, clause_id in records:
        if clause_id not in active_ids or len(existing) > len(candidate):
            continue
        if checked >= 256:
            break
        checked += 1
        if first_order_clause_subsumes(
            existing, candidate, max_match_attempts=32, metrics=metrics
        ) is True:
            return True
    return False


def _apply_backward_subsumption(
    candidate: Clause,
    candidate_id: str,
    records: list[tuple[Clause, str]],
    active_ids: set[str],
    *,
    max_records: int = 256,
    metrics: dict[str, int] | None = None,
) -> int:
    """Deactivate redundant active clauses without deleting proof history.

    The records list is the immutable-in-purpose proof archive. Only active_ids
    changes; every parent clause remains available for certificate replay.
    Unknown matcher outcomes and records beyond the scan budget are retained.
    """
    checked = 0
    deactivated = 0
    for existing, existing_id in reversed(records):
        if existing_id == candidate_id or existing_id not in active_ids:
            continue
        if len(candidate) > len(existing):
            continue
        if checked >= max_records:
            break
        checked += 1
        if first_order_clause_subsumes(
            candidate, existing, max_match_attempts=32, metrics=metrics
        ) is True:
            active_ids.discard(existing_id)
            deactivated += 1
    return deactivated


def _clause_selection_weight(clause: Clause) -> int:
    """Estimate clause cost, rewarding immediate same-polarity factoring."""
    weight = 8 * len(clause)
    for literal in clause:
        if literal.negated:
            weight += 1
        for term in literal.arguments:
            weight += 2 * _term_depth(term)
            stack = [term]
            while stack:
                current = stack.pop()
                if current.kind == "function":
                    weight += 1
                stack.extend(current.arguments)
    if has_first_order_factoring_opportunity(clause):
        weight = max(0, weight - 8)
    return weight


def _select_next_given_clause(
    records: list[tuple[Clause, str]],
    active_ids: set[str],
    processed_ids: set[str],
    selection_round: int,
    *,
    strategy: TypingLiteral["fifo", "weighted"] = "weighted",
    weight_cache: dict[str, int] | None = None,
) -> tuple[Clause, str] | None:
    """Select the next active clause using FIFO or aged weighted ordering."""
    if strategy == "fifo":
        for clause, clause_id in records:
            if clause_id in active_ids and clause_id not in processed_ids:
                return clause, clause_id
        return None
    if strategy != "weighted":
        raise ValueError("given_clause_strategy must be 'fifo' or 'weighted'.")

    best: tuple[int, int, Clause, str] | None = None
    for insertion_order, (clause, clause_id) in enumerate(records):
        if clause_id not in active_ids or clause_id in processed_ids:
            continue
        age = max(0, selection_round - insertion_order)
        if weight_cache is None:
            base_weight = _clause_selection_weight(clause)
        else:
            base_weight = weight_cache.get(clause_id, -1)
            if base_weight < 0:
                base_weight = _clause_selection_weight(clause)
                weight_cache[clause_id] = base_weight
        effective_weight = max(0, base_weight - age // 4)
        candidate = (effective_weight, insertion_order, clause, clause_id)
        if best is None or candidate[:2] < best[:2]:
            best = candidate
    if best is None:
        return None
    return best[2], best[3]


def build_first_order_resolution_refutation(
    clauses: tuple[Clause, ...],
    *,
    max_resolution_steps: int = 10_000,
    max_clauses: int = 5_000,
    max_term_depth: int = 12,
    max_literals_per_clause: int = 64,
    given_clause_strategy: TypingLiteral["fifo", "weighted"] = "weighted",
) -> FirstOrderResolutionSearchResult:
    """Search for a first-order refutation under hard bounds and a selectable policy."""
    if given_clause_strategy not in {"fifo", "weighted"}:
        raise ValueError("given_clause_strategy must be 'fifo' or 'weighted'.")
    if not 1 <= max_resolution_steps <= 50_000:
        raise ValueError("max_resolution_steps must be between 1 and 50,000.")
    if not 1 <= max_clauses <= 20_000:
        raise ValueError("max_clauses must be between 1 and 20,000.")
    if not 0 <= max_term_depth <= 64:
        raise ValueError("max_term_depth must be between 0 and 64.")
    if not 1 <= max_literals_per_clause <= 256:
        raise ValueError("max_literals_per_clause must be between 1 and 256.")

    work_metrics = {
        "binary_resolution_unification_attempts": 0,
        "subsumption_calls": 0,
        "subsumption_literal_match_attempts": 0,
    }
    digest = _clauses_digest(clauses)
    if len(clauses) > max_clauses or any(
        not _clause_within_bounds(
            clause,
            max_term_depth=max_term_depth,
            max_literals=max_literals_per_clause,
        )
        for clause in clauses
    ):
        return FirstOrderResolutionSearchResult(
            status="unknown",
            generated_steps=0,
            binary_resolution_unification_attempts=(
                                work_metrics["binary_resolution_unification_attempts"]
                            ),
            subsumption_calls=work_metrics["subsumption_calls"],
            subsumption_literal_match_attempts=work_metrics["subsumption_literal_match_attempts"],
            assurance="resource_budget_or_term_bound_reached",
        )
    known: dict[tuple, str] = {}
    # records is the proof archive; active_ids is the separate search frontier.
    records: list[tuple[Clause, str]] = []
    active_ids: set[str] = set()
    for index, clause in enumerate(clauses):
        key = _clause_key(clause)
        if key in known:
            continue
        clause_id = f"p{index:06d}"
        known[key] = clause_id
        records.append((clause, clause_id))
        active_ids.add(clause_id)
        _apply_backward_subsumption(
            clause, clause_id, records, active_ids, metrics=work_metrics
        )
        if not clause:
            certificate = FirstOrderResolutionCertificate(
                input_digest=digest, steps=(), empty_clause_id=clause_id
            )
            return FirstOrderResolutionSearchResult(
                status="refutation_found",
                certificate=certificate,
                generated_steps=0,
                binary_resolution_unification_attempts=(
                                work_metrics["binary_resolution_unification_attempts"]
                            ),
                subsumption_calls=work_metrics["subsumption_calls"],
                subsumption_literal_match_attempts=work_metrics["subsumption_literal_match_attempts"],
                assurance="certificate_generated_not_yet_verified",
            )

    steps: list[FirstOrderResolutionStep] = []
    processed_ids: set[str] = set()
    paired_ids: set[tuple[str, str]] = set()
    selection_round = 0
    selection_weight_cache: dict[str, int] = {}
    pruned = False
    while True:
        selected = _select_next_given_clause(
            records,
            active_ids,
            processed_ids,
            selection_round,
            strategy=given_clause_strategy,
            weight_cache=selection_weight_cache,
        )
        if selected is None:
            break
        right_clause, right_id = selected
        processed_ids.add(right_id)
        selection_round += 1
        for inference in factor_first_order_clause(right_clause):
            resolvent = inference.resolvent
            if not _clause_within_bounds(
                resolvent,
                max_term_depth=max_term_depth,
                max_literals=max_literals_per_clause,
            ):
                pruned = True
                continue
            key = _clause_key(resolvent)
            if key in known or _is_forward_subsumed(resolvent, records, active_ids, metrics=work_metrics):
                continue
            if len(steps) >= max_resolution_steps or len(records) >= max_clauses:
                return FirstOrderResolutionSearchResult(
                    status="unknown",
                    generated_steps=len(steps),
                    binary_resolution_unification_attempts=(
                                work_metrics["binary_resolution_unification_attempts"]
                            ),
                    subsumption_calls=work_metrics["subsumption_calls"],
                    subsumption_literal_match_attempts=work_metrics["subsumption_literal_match_attempts"],
                    assurance="resource_budget_or_term_bound_reached",
                )
            step_id = f"f{len(steps):06d}"
            steps.append(FirstOrderResolutionStep(
                step_id=step_id,
                left_parent=right_id,
                right_parent=right_id,
                inference=inference,
            ))
            known[key] = step_id
            records.append((resolvent, step_id))
            active_ids.add(step_id)
            _apply_backward_subsumption(
                resolvent, step_id, records, active_ids, metrics=work_metrics
            )
            if not resolvent:
                certificate = FirstOrderResolutionCertificate(
                    input_digest=digest,
                    steps=tuple(steps),
                    empty_clause_id=step_id,
                )
                return FirstOrderResolutionSearchResult(
                    status="refutation_found",
                    certificate=certificate,
                    generated_steps=len(steps),
                    binary_resolution_unification_attempts=(
                                work_metrics["binary_resolution_unification_attempts"]
                            ),
                    subsumption_calls=work_metrics["subsumption_calls"],
                    subsumption_literal_match_attempts=work_metrics["subsumption_literal_match_attempts"],
                    assurance="certificate_generated_not_yet_verified",
                )

        for inference in resolve_negative_equalities(right_clause):
            resolvent = inference.resolvent
            if not _clause_within_bounds(
                resolvent,
                max_term_depth=max_term_depth,
                max_literals=max_literals_per_clause,
            ):
                pruned = True
                continue
            key = _clause_key(resolvent)
            if key in known or _is_forward_subsumed(resolvent, records, active_ids, metrics=work_metrics):
                continue
            if len(steps) >= max_resolution_steps or len(records) >= max_clauses:
                return FirstOrderResolutionSearchResult(
                    status="unknown",
                    generated_steps=len(steps),
                    binary_resolution_unification_attempts=(
                                work_metrics["binary_resolution_unification_attempts"]
                            ),
                    subsumption_calls=work_metrics["subsumption_calls"],
                    subsumption_literal_match_attempts=work_metrics["subsumption_literal_match_attempts"],
                    assurance="resource_budget_or_term_bound_reached",
                )
            step_id = f"f{len(steps):06d}"
            steps.append(FirstOrderResolutionStep(
                step_id=step_id,
                left_parent=right_id,
                right_parent=right_id,
                inference=inference,
            ))
            known[key] = step_id
            records.append((resolvent, step_id))
            active_ids.add(step_id)
            _apply_backward_subsumption(
                resolvent, step_id, records, active_ids, metrics=work_metrics
            )
            if not resolvent:
                certificate = FirstOrderResolutionCertificate(
                    input_digest=digest,
                    steps=tuple(steps),
                    empty_clause_id=step_id,
                )
                return FirstOrderResolutionSearchResult(
                    status="refutation_found",
                    certificate=certificate,
                    generated_steps=len(steps),
                    binary_resolution_unification_attempts=(
                                work_metrics["binary_resolution_unification_attempts"]
                            ),
                    subsumption_calls=work_metrics["subsumption_calls"],
                    subsumption_literal_match_attempts=work_metrics["subsumption_literal_match_attempts"],
                    assurance="certificate_generated_not_yet_verified",
                )

        for left_clause, left_id in records:
            if right_id not in active_ids:
                break
            if left_id == right_id or left_id not in active_ids:
                continue
            # FIFO must retain the historical "previous clauses only" pairing
            # order; weighted mode pairs every active unordered pair once.
            if given_clause_strategy == "fifo" and left_id not in processed_ids:
                continue
            pair_id = tuple(sorted((left_id, right_id)))
            if pair_id in paired_ids:
                continue
            paired_ids.add(pair_id)
            for inference in resolve_first_order_clauses(
                left_clause, right_clause, metrics=work_metrics
            ):
                resolvent = inference.resolvent
                if not _clause_within_bounds(
                    resolvent,
                    max_term_depth=max_term_depth,
                    max_literals=max_literals_per_clause,
                ):
                    pruned = True
                    continue
                key = _clause_key(resolvent)
                if key in known or _is_forward_subsumed(
                    resolvent, records, active_ids, metrics=work_metrics
                ):
                    continue
                if len(steps) >= max_resolution_steps or len(records) >= max_clauses:
                    return FirstOrderResolutionSearchResult(
                        status="unknown",
                        generated_steps=len(steps),
                        binary_resolution_unification_attempts=(
                                work_metrics["binary_resolution_unification_attempts"]
                            ),
                        subsumption_calls=work_metrics["subsumption_calls"],
                        subsumption_literal_match_attempts=work_metrics["subsumption_literal_match_attempts"],
                        assurance="resource_budget_or_term_bound_reached",
                    )
                step_id = f"f{len(steps):06d}"
                step = FirstOrderResolutionStep(
                    step_id=step_id,
                    left_parent=left_id,
                    right_parent=right_id,
                    inference=inference,
                )
                steps.append(step)
                known[key] = step_id
                records.append((resolvent, step_id))
                active_ids.add(step_id)
                _apply_backward_subsumption(
                    resolvent, step_id, records, active_ids, metrics=work_metrics
                )
                if not resolvent:
                    certificate = FirstOrderResolutionCertificate(
                        input_digest=digest,
                        steps=tuple(steps),
                        empty_clause_id=step_id,
                    )
                    return FirstOrderResolutionSearchResult(
                        status="refutation_found",
                        certificate=certificate,
                        generated_steps=len(steps),
                        binary_resolution_unification_attempts=(
                                work_metrics["binary_resolution_unification_attempts"]
                            ),
                        subsumption_calls=work_metrics["subsumption_calls"],
                        subsumption_literal_match_attempts=work_metrics["subsumption_literal_match_attempts"],
                        assurance="certificate_generated_not_yet_verified",
                    )
            for source_clause, source_id, target_clause, target_id in (
                (left_clause, left_id, right_clause, right_id),
                (right_clause, right_id, left_clause, left_id),
            ):
                for inference in superpose_first_order_clauses(
                    source_clause, target_clause
                ):
                    resolvent = inference.resolvent
                    if not _clause_within_bounds(
                        resolvent,
                        max_term_depth=max_term_depth,
                        max_literals=max_literals_per_clause,
                    ):
                        pruned = True
                        continue
                    key = _clause_key(resolvent)
                    if key in known or _is_forward_subsumed(
                        resolvent, records, active_ids, metrics=work_metrics
                    ):
                        continue
                    if (
                        len(steps) >= max_resolution_steps
                        or len(records) >= max_clauses
                    ):
                        return FirstOrderResolutionSearchResult(
                            status="unknown",
                            generated_steps=len(steps),
                            binary_resolution_unification_attempts=(
                                work_metrics["binary_resolution_unification_attempts"]
                            ),
                            subsumption_calls=work_metrics["subsumption_calls"],
                            subsumption_literal_match_attempts=work_metrics["subsumption_literal_match_attempts"],
                            assurance="resource_budget_or_term_bound_reached",
                        )
                    step_id = f"f{len(steps):06d}"
                    steps.append(FirstOrderResolutionStep(
                        step_id=step_id,
                        left_parent=source_id,
                        right_parent=target_id,
                        inference=inference,
                    ))
                    known[key] = step_id
                    records.append((resolvent, step_id))
                    active_ids.add(step_id)
                    _apply_backward_subsumption(
                        resolvent, step_id, records, active_ids, metrics=work_metrics
                    )
                    if not resolvent:
                        certificate = FirstOrderResolutionCertificate(
                            input_digest=digest,
                            steps=tuple(steps),
                            empty_clause_id=step_id,
                        )
                        return FirstOrderResolutionSearchResult(
                            status="refutation_found",
                            certificate=certificate,
                            generated_steps=len(steps),
                            binary_resolution_unification_attempts=(
                                work_metrics["binary_resolution_unification_attempts"]
                            ),
                            subsumption_calls=work_metrics["subsumption_calls"],
                            subsumption_literal_match_attempts=work_metrics["subsumption_literal_match_attempts"],
                            assurance="certificate_generated_not_yet_verified",
                        )
    if pruned:
        return FirstOrderResolutionSearchResult(
            status="unknown",
            generated_steps=len(steps),
            binary_resolution_unification_attempts=(
                                work_metrics["binary_resolution_unification_attempts"]
                            ),
            subsumption_calls=work_metrics["subsumption_calls"],
            subsumption_literal_match_attempts=work_metrics["subsumption_literal_match_attempts"],
            assurance="resource_budget_or_term_bound_reached",
        )
    return FirstOrderResolutionSearchResult(
        status="no_refutation_found",
        generated_steps=len(steps),
        binary_resolution_unification_attempts=(
                                work_metrics["binary_resolution_unification_attempts"]
                            ),
        subsumption_calls=work_metrics["subsumption_calls"],
        subsumption_literal_match_attempts=work_metrics["subsumption_literal_match_attempts"],
        assurance="search_exhausted_without_refutation_not_a_model",
    )


def verify_first_order_resolution_refutation(
    clauses: tuple[Clause, ...],
    certificate: FirstOrderResolutionCertificate,
) -> FirstOrderResolutionVerification:
    """Replay every recorded step using the independent single-step checker."""
    if certificate.input_digest != _clauses_digest(clauses):
        return FirstOrderResolutionVerification(
            valid=False,
            checked_steps=0,
            reason="Input clause digest does not match the certificate.",
        )

    known: dict[str, Clause] = {
        f"p{index:06d}": clause for index, clause in enumerate(clauses)
    }
    seen: set[str] = set()
    for index, step in enumerate(certificate.steps):
        if step.step_id in known or step.step_id in seen:
            return FirstOrderResolutionVerification(
                valid=False,
                checked_steps=index,
                reason="Duplicate proof step identifier.",
            )
        left = known.get(step.left_parent)
        right = known.get(step.right_parent)
        if left is None or right is None:
            return FirstOrderResolutionVerification(
                valid=False,
                checked_steps=index,
                reason="A parent is missing or appears after its child.",
            )
        if isinstance(step.inference, FactoringInference):
            factor_valid = verify_first_order_factoring_inference(
                left, step.inference
            )
            if step.left_parent != step.right_parent or not factor_valid:
                return FirstOrderResolutionVerification(
                    valid=False,
                    checked_steps=index,
                    reason="Independent checker rejected a factoring inference.",
                )
        elif isinstance(step.inference, EqualityResolutionInference):
            if (
                step.left_parent != step.right_parent
                or not verify_equality_resolution(left, step.inference)
            ):
                return FirstOrderResolutionVerification(
                    valid=False,
                    checked_steps=index,
                    reason="Independent checker rejected equality resolution.",
                )
        elif isinstance(step.inference, SuperpositionInference):
            if not verify_superposition(left, right, step.inference):
                return FirstOrderResolutionVerification(
                    valid=False,
                    checked_steps=index,
                    reason="Independent checker rejected superposition.",
                )
        elif not verify_first_order_resolution_inference(
            left, right, step.inference
        ):
            return FirstOrderResolutionVerification(
                valid=False,
                checked_steps=index,
                reason="Independent checker rejected a resolution inference.",
            )
        known[step.step_id] = step.inference.resolvent
        seen.add(step.step_id)

    final_clause = known.get(certificate.empty_clause_id)
    if final_clause is None:
        return FirstOrderResolutionVerification(
            valid=False,
            checked_steps=len(certificate.steps),
            reason="The declared empty-clause step does not exist.",
        )
    if final_clause:
        return FirstOrderResolutionVerification(
            valid=False,
            checked_steps=len(certificate.steps),
            reason="The declared final clause is not empty.",
        )
    if (
        certificate.steps
        and certificate.steps[-1].step_id != certificate.empty_clause_id
    ):
        return FirstOrderResolutionVerification(
            valid=False,
            checked_steps=len(certificate.steps),
            reason="The empty clause must be the final proof step.",
        )
    return FirstOrderResolutionVerification(
        valid=True,
        checked_steps=len(certificate.steps),
        reason="All steps replayed successfully and the empty clause was derived.",
    )


def prove_first_order_entailment(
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
    given_clause_strategy: TypingLiteral["fifo", "weighted"] = "weighted",
) -> FirstOrderEntailmentResult:
    """Attempt entailment by refuting premises together with negated conclusion.

    Only an independently verified empty-clause certificate yields
    entailed_verified. Failure to find a refutation is not treated as a
    countermodel or proof of non-entailment.
    """
    from model_council.engine.first_order_clausification import (
        clausify_first_order_formula,
    )

    if not isinstance(conclusion, FirstOrderFormula):
        raise TypeError("conclusion must be a FirstOrderFormula.")
    if any(not isinstance(item, FirstOrderFormula) for item in premises):
        raise TypeError("Every premise must be a FirstOrderFormula.")

    negated_conclusion = FirstOrderFormula(
        operator="not", operands=(conclusion,)
    )
    components = tuple(premises) + (negated_conclusion,)
    target = (
        components[0]
        if len(components) == 1
        else FirstOrderFormula(operator="and", operands=components)
    )
    cnf = clausify_first_order_formula(
        target,
        max_clauses=max_cnf_clauses,
        max_literals=max_cnf_literals,
    )
    if cnf.status != "complete":
        return FirstOrderEntailmentResult(
            status="clausification_budget_exceeded",
            search_steps=0,
            clausification_expression_nodes=cnf.expression_nodes_visited,
            clausification_recursive_calls=cnf.cnf_recursive_calls,
            clausification_distribution_pairs=cnf.cnf_distribution_pairs,
            clausification_normalization_calls=cnf.cnf_normalization_calls,
            assurance=cnf.reason,
            input_formula_digest=cnf.input_digest,
            standardized_variables=cnf.standardized_variables,
            skolem_symbols=cnf.skolem_symbols,
            skolem_dependencies=cnf.skolem_dependencies,
            standardized_variable_bindings=cnf.standardized_variable_bindings,
            skolem_bindings=cnf.skolem_bindings,
        )

    provenance = {
        "clausification_expression_nodes": cnf.expression_nodes_visited,
        "clausification_recursive_calls": cnf.cnf_recursive_calls,
        "clausification_distribution_pairs": cnf.cnf_distribution_pairs,
        "clausification_normalization_calls": cnf.cnf_normalization_calls,
        "clausification_output_clauses": cnf.output_clause_count,
        "clausification_output_literals": cnf.output_literal_count,
        "input_formula_digest": cnf.input_digest,
        "clauses": cnf.clauses,
        "standardized_variables": cnf.standardized_variables,
        "skolem_symbols": cnf.skolem_symbols,
        "skolem_dependencies": cnf.skolem_dependencies,
        "standardized_variable_bindings": cnf.standardized_variable_bindings,
        "skolem_bindings": cnf.skolem_bindings,
    }
    search = build_first_order_resolution_refutation(
        cnf.clauses,
        max_resolution_steps=max_resolution_steps,
        max_clauses=max_clauses,
        max_term_depth=max_term_depth,
        max_literals_per_clause=max_literals_per_clause,
        given_clause_strategy=given_clause_strategy,
    )
    if search.status in {"no_refutation_found", "unknown"}:
        model_search = find_finite_first_order_model(
            cnf.clauses,
            max_domain_size=max_model_domain_size,
            max_interpretations=max_model_interpretations,
            max_assignment_checks=max_model_assignment_checks,
        )
        if model_search.certificate is not None:
            model_verification = verify_finite_model(
                cnf.clauses,
                model_search.certificate,
                max_assignment_checks=max_model_assignment_checks,
            )
            if not model_verification.valid:
                return FirstOrderEntailmentResult(
                    status="model_certificate_rejected",
                    model_certificate=model_search.certificate,
                    model_verification=model_verification,
                    search_steps=search.generated_steps,
                    binary_resolution_unification_attempts=search.binary_resolution_unification_attempts,
                    subsumption_calls=search.subsumption_calls,
                    subsumption_literal_match_attempts=search.subsumption_literal_match_attempts,
                    model_search_interpretations=model_search.candidates_checked,
                    model_search_assignment_checks=model_search.assignment_checks,
                    model_verification_assignment_checks=model_verification.checked_assignments,
                    assurance=(
                        "The independent finite-model checker rejected the "
                        "candidate interpretation."
                    ),
                    **provenance,
                )
            return FirstOrderEntailmentResult(
                status="not_entailed_verified",
                model_certificate=model_search.certificate,
                model_verification=model_verification,
                search_steps=search.generated_steps,
                binary_resolution_unification_attempts=search.binary_resolution_unification_attempts,
                subsumption_calls=search.subsumption_calls,
                subsumption_literal_match_attempts=search.subsumption_literal_match_attempts,
                model_search_interpretations=model_search.candidates_checked,
                model_search_assignment_checks=model_search.assignment_checks,
                model_verification_assignment_checks=model_verification.checked_assignments,
                assurance=(
                    "An independently checked finite model satisfies the "
                    "Skolemized premises plus negated conclusion."
                ),
                **provenance,
            )
        if search.status == "no_refutation_found":
            return FirstOrderEntailmentResult(
                status="no_refutation_found",
                search_steps=search.generated_steps,
                binary_resolution_unification_attempts=search.binary_resolution_unification_attempts,
                subsumption_calls=search.subsumption_calls,
                subsumption_literal_match_attempts=search.subsumption_literal_match_attempts,
                model_search_interpretations=model_search.candidates_checked,
                model_search_assignment_checks=model_search.assignment_checks,
                assurance=(
                    search.assurance + " " + model_search.assurance
                ),
                **provenance,
            )
        return FirstOrderEntailmentResult(
            status="unknown",
            search_steps=search.generated_steps,
            binary_resolution_unification_attempts=search.binary_resolution_unification_attempts,
            subsumption_calls=search.subsumption_calls,
            subsumption_literal_match_attempts=search.subsumption_literal_match_attempts,
            model_search_interpretations=model_search.candidates_checked,
            model_search_assignment_checks=model_search.assignment_checks,
            assurance=search.assurance + " " + model_search.assurance,
            **provenance,
        )
    if search.certificate is None:
        return FirstOrderEntailmentResult(
            status="unknown",
            search_steps=search.generated_steps,
            binary_resolution_unification_attempts=search.binary_resolution_unification_attempts,
            subsumption_calls=search.subsumption_calls,
            subsumption_literal_match_attempts=search.subsumption_literal_match_attempts,
            assurance=search.assurance,
            **provenance,
        )

    verification = verify_first_order_resolution_refutation(
        cnf.clauses, search.certificate
    )
    if not verification.valid:
        return FirstOrderEntailmentResult(
            status="certificate_rejected",
            certificate=search.certificate,
            verification=verification,
            search_steps=search.generated_steps,
            binary_resolution_unification_attempts=search.binary_resolution_unification_attempts,
            subsumption_calls=search.subsumption_calls,
            subsumption_literal_match_attempts=search.subsumption_literal_match_attempts,
            assurance="Independent proof replay rejected the generated certificate.",
            **provenance,
        )
    return FirstOrderEntailmentResult(
        status="entailed_verified",
        certificate=search.certificate,
        verification=verification,
        search_steps=search.generated_steps,
        binary_resolution_unification_attempts=search.binary_resolution_unification_attempts,
        subsumption_calls=search.subsumption_calls,
        subsumption_literal_match_attempts=search.subsumption_literal_match_attempts,
        assurance="A first-order resolution refutation was independently replayed.",
        **provenance,
    )
