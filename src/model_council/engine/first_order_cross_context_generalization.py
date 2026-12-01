"""Cross-context support synthesis and held-out checking for relation laws.

Candidate schemas and relation names are derived from training contexts only.
Each training context must independently entail a candidate and provide a
verified sufficient support. Holdout contexts are never used to generate or
rank candidates; they are used only for a final independent entailment check.
"""
from __future__ import annotations

import hashlib
import json
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from model_council.engine.first_order_logic import FirstOrderFormula
from model_council.engine.first_order_relation_law_discovery import (
    RelationLaw,
    _make_law,
    _predicate_arities,
)
from model_council.engine.first_order_resolution_search import (
    prove_first_order_entailment,
)
from model_council.engine.first_order_support_minimization import (
    minimize_entailment_support,
)


class RelationPremiseContext(BaseModel):
    """Named, isolated premise set used as one evidence context."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    context_id: str = Field(min_length=1, max_length=120)
    premises: tuple[FirstOrderFormula, ...] = Field(min_length=1)


class ContextSupportEvidence(BaseModel):
    """Minimized sufficient support from one training context."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    context_id: str
    support_indices: tuple[int, ...]
    support_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    proof_certificate_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    minimality_status: str
    entailment_checks: int = Field(ge=0)


class HoldoutEvidence(BaseModel):
    """Independent result for one context excluded from candidate generation."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    context_id: str
    status: Literal["proved", "refuted_by_finite_model", "unknown"]
    proof_certificate_digest: str | None = Field(
        default=None, pattern=r"^[0-9a-f]{64}$"
    )
    countermodel_digest: str | None = Field(
        default=None, pattern=r"^[0-9a-f]{64}$"
    )
    search_steps: int = Field(ge=0)
    assurance: str


class CrossContextLawCandidate(BaseModel):
    """A training-supported law with explicit held-out disposition."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    relation: str
    law: RelationLaw
    conjecture_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    training_context_ids: tuple[str, ...]
    training_supports: tuple[ContextSupportEvidence, ...]
    held_out_contexts: tuple[HoldoutEvidence, ...]
    generalization_status: Literal[
        "held_out_verified", "held_out_refuted", "held_out_unknown"
    ]
    assurance: str


class CrossContextGeneralizationReport(BaseModel):
    """Auditable train/holdout experiment with separated evidence channels."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    training_context_ids: tuple[str, ...]
    holdout_context_ids: tuple[str, ...]
    training_signature_intersection: tuple[str, ...]
    generated_candidates: int = Field(ge=0)
    candidates: tuple[CrossContextLawCandidate, ...]
    experiment_digest: str = Field(pattern=r"^[0-9a-f]{64}$")


def _digest(value: object) -> str:
    encoded = json.dumps(
        value, ensure_ascii=True, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _binary_relations(context: RelationPremiseContext) -> set[str]:
    arities = _predicate_arities(context.premises)
    return {name for name, values in arities.items() if values == {2}}


def _validate_contexts(
    contexts: tuple[RelationPremiseContext, ...], label: str
) -> None:
    if not contexts:
        raise ValueError(f"At least one {label} context is required.")
    if any(not isinstance(item, RelationPremiseContext) for item in contexts):
        raise TypeError(f"Every {label} item must be a RelationPremiseContext.")
    identifiers = [item.context_id for item in contexts]
    if len(set(identifiers)) != len(identifiers):
        raise ValueError(f"{label} context IDs must be unique.")


def synthesize_relation_laws_across_contexts(
    training_contexts: tuple[RelationPremiseContext, ...],
    holdout_contexts: tuple[RelationPremiseContext, ...],
    *,
    laws: tuple[RelationLaw, ...] = ("reflexive", "symmetric", "transitive"),
    min_training_contexts: int = 2,
    max_candidates: int = 256,
    max_entailment_checks: int = 128,
    max_resolution_steps: int = 2_000,
    max_clauses: int = 1_000,
    max_model_domain_size: int = 2,
    max_model_interpretations: int = 2_000,
    max_model_assignment_checks: int = 20_000,
) -> CrossContextGeneralizationReport:
    """Synthesize recurring law evidence from training contexts, then hold out.

    A candidate is emitted only when its exact typed relation occurs with
    arity two in every training context and at least min_training_contexts
    contexts independently establish a minimized sufficient support.
    Holdout contexts do not influence candidate generation, support selection,
    or candidate ranking. They only receive a fresh entailment attempt.
    """
    _validate_contexts(training_contexts, "training")
    _validate_contexts(holdout_contexts, "holdout")
    all_ids = [item.context_id for item in training_contexts + holdout_contexts]
    if len(set(all_ids)) != len(all_ids):
        raise ValueError("Training and holdout context IDs must be globally unique.")
    if not 1 <= min_training_contexts <= len(training_contexts):
        raise ValueError("min_training_contexts must fit the training context count.")
    allowed = {"reflexive", "symmetric", "transitive"}
    if not laws or len(set(laws)) != len(laws) or any(item not in allowed for item in laws):
        raise ValueError("laws must be a non-empty unique subset of supported laws.")
    if not 1 <= max_candidates <= 4_096:
        raise ValueError("max_candidates must be between 1 and 4,096.")

    relation_sets = [_binary_relations(item) for item in training_contexts]
    signature = tuple(sorted(set.intersection(*relation_sets)))
    candidate_count = len(signature) * len(laws)
    if candidate_count > max_candidates:
        raise ValueError(
            f"Candidate space ({candidate_count}) exceeds max_candidates ({max_candidates})."
        )

    candidates: list[CrossContextLawCandidate] = []
    for relation in signature:
        for law in laws:
            conjecture = _make_law(relation, law)
            conjecture_digest = _digest(conjecture.model_dump(mode="json"))
            supports: list[ContextSupportEvidence] = []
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
                if (
                    report.status == "sufficient_verified"
                    and report.proof_certificate_digest is not None
                ):
                    supports.append(
                        ContextSupportEvidence(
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
                if relation not in _binary_relations(context):
                    holdout_results.append(
                        HoldoutEvidence(
                            context_id=context.context_id,
                            status="unknown",
                            search_steps=0,
                            assurance=(
                                "The training-derived relation symbol is absent "
                                "or not consistently binary in this holdout context."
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
                                "Independent proof replay accepted on a context "
                                "excluded from candidate generation."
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
                                "refutes the law in this holdout context."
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

            if any(item.status == "refuted_by_finite_model" for item in holdout_results):
                generalization_status = "held_out_refuted"
                assurance = (
                    "At least one independent holdout context contains a "
                    "verified countermodel; the proposed generalization is "
                    "not universal across contexts."
                )
            elif holdout_results and all(item.status == "proved" for item in holdout_results):
                generalization_status = "held_out_verified"
                assurance = (
                    "Every supplied holdout context independently yielded a "
                    "replay-verified proof. This is finite-suite evidence, "
                    "not unrestricted generality."
                )
            else:
                generalization_status = "held_out_unknown"
                assurance = (
                    "The holdout suite did not establish the law in every "
                    "context; unknown outcomes are not counted as support."
                )

            candidates.append(
                CrossContextLawCandidate(
                    relation=relation,
                    law=law,
                    conjecture_digest=conjecture_digest,
                    training_context_ids=tuple(item.context_id for item in training_contexts),
                    training_supports=tuple(supports),
                    held_out_contexts=tuple(holdout_results),
                    generalization_status=generalization_status,
                    assurance=assurance,
                )
            )

    experiment_payload = {
        "training": [
            {
                "id": item.context_id,
                "premises": [formula.model_dump(mode="json") for formula in item.premises],
            }
            for item in training_contexts
        ],
        "holdout": [
            {
                "id": item.context_id,
                "premises": [formula.model_dump(mode="json") for formula in item.premises],
            }
            for item in holdout_contexts
        ],
        "laws": laws,
        "min_training_contexts": min_training_contexts,
    }
    return CrossContextGeneralizationReport(
        training_context_ids=tuple(item.context_id for item in training_contexts),
        holdout_context_ids=tuple(item.context_id for item in holdout_contexts),
        training_signature_intersection=signature,
        generated_candidates=len(candidates),
        candidates=tuple(candidates),
        experiment_digest=_digest(experiment_payload),
    )
