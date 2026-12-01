"""Reproducible bounded comparison of Horn induction strategies.

Run with: uv run python scripts/benchmark_horn_cegis.py
The synthetic target is known by construction. Timings are descriptive, not
proof of general superiority. Each strategy receives the same per-call solver
ceilings; total candidate and proof-work counters are reported separately.
"""
from __future__ import annotations

import json
import platform
import statistics
import time

from model_council.engine.first_order_cross_context_generalization import (
    RelationPremiseContext,
)
from model_council.engine.first_order_horn_cegis import (
    refine_relational_horn_rules_with_counterexamples,
)
from model_council.engine.first_order_horn_rule_induction import (
    induce_relational_horn_rules,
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


def context(
    context_id: str,
    *,
    negative: bool = False,
    bridge: str = "U",
    guarded_bridge: bool = False,
) -> RelationPremiseContext:
    x, y = variable("x"), variable("y")
    target = forall(
        "x",
        forall(
            "y",
            FirstOrderFormula(
                operator="implies",
                operands=(
                    FirstOrderFormula(
                        operator="and",
                        operands=(predicate("R", x, y), predicate("S", x, y)),
                    ),
                    predicate("S", y, x),
                ),
            ),
        ),
    )
    seed = forall(
        "x",
        forall(
            "y",
            FirstOrderFormula(
                operator="implies",
                operands=(predicate("R", x, y), predicate("S", y, x)),
            ),
        ),
    )
    if negative:
        premises = (
            forall("x", forall("y", predicate("R", x, y))),
            forall(
                "x",
                forall(
                    "y",
                    FirstOrderFormula(
                        operator="not", operands=(predicate("S", x, y),)
                    ),
                ),
            ),
        )
    else:
        bridge_atom = predicate(bridge, x, y)
        bridge_antecedent = predicate("R", x, y)
        if guarded_bridge:
            bridge_antecedent = FirstOrderFormula(
                operator="and",
                operands=(bridge_antecedent, predicate("S", x, y)),
            )
        bridge_left = forall(
            "x",
            forall(
                "y",
                FirstOrderFormula(
                    operator="implies",
                    operands=(bridge_antecedent, bridge_atom),
                ),
            ),
        )
        bridge_right = forall(
            "x",
            forall(
                "y",
                FirstOrderFormula(
                    operator="implies",
                    operands=(bridge_atom, predicate("S", y, x)),
                ),
            ),
        )
        background = forall(
            "x",
            forall(
                "y",
                FirstOrderFormula(
                    operator="implies",
                    operands=(predicate("S", x, y), predicate("S", x, y)),
                ),
            ),
        )
        premises = (bridge_left, bridge_right, background)
        if target in premises or seed in premises:
            raise RuntimeError("Seed/target rule leaked into a positive benchmark context.")
    return RelationPremiseContext(context_id=context_id, premises=premises)


TRAIN = (context("train-a", bridge="U"), context("train-b", bridge="V"))
REFINEMENT = (context("refine-negative", negative=True),)
BLIND = (context("blind-a", bridge="W", guarded_bridge=True),)
TARGET_BODY = ("R(x,y)", "S(x,y)")
TARGET_HEAD = "S(y,x)"
BUDGETS = {
    "variable_pool": ("x", "y"),
    "min_training_contexts": 2,
    "max_candidates": 256,
    "max_entailment_checks": 128,
    "max_resolution_steps": 2_000,
    "max_clauses": 1_000,
    "max_model_domain_size": 2,
    "max_model_interpretations": 500,
    "max_model_assignment_checks": 8_000,
}


REPETITIONS = 5


def repeated(label: str, operation):
    reports = []
    durations = []
    for _ in range(REPETITIONS):
        started = time.perf_counter()
        reports.append(operation())
        durations.append(time.perf_counter() - started)
    return reports, {
        "strategy": label,
        "repetitions": REPETITIONS,
        "elapsed_seconds_median": round(statistics.median(durations), 6),
        "elapsed_seconds_min": round(min(durations), 6),
        "elapsed_seconds_max": round(max(durations), 6),
    }


def universal(names: tuple[str, ...], formula: FirstOrderFormula) -> FirstOrderFormula:
    for name in reversed(names):
        formula = forall(name, formula)
    return formula


def structured_case(task_id: str, guard: str):
    x, y, z = variable("x"), variable("y"), variable("z")
    variable_names = ("x", "y", "z") if guard in {"path_join", "fork_join"} else ("x", "y")
    if guard == "path_join":
        seed_body = predicate("R", x, y)
        seed_head = predicate("T", x, z)
        guard_atom = predicate("S", y, z)
        target_body = (seed_body, guard_atom)
        target_head = seed_head
        negative_premises = (
            universal(("x", "y"), predicate("R", x, y)),
            universal(
                ("x", "z"),
                FirstOrderFormula(
                    operator="not", operands=(predicate("T", x, z),)
                ),
            ),
            universal(
                ("y", "z"),
                FirstOrderFormula(
                    operator="not", operands=(predicate("S", y, z),)
                ),
            ),
        )
        body = ("R(x,y)", "S(y,z)")
        head = "T(x,z)"
    elif guard == "fork_join":
        seed_body = predicate("R", x, y)
        seed_head = predicate("T", y, z)
        guard_atom = predicate("S", x, z)
        target_body = (seed_body, guard_atom)
        target_head = seed_head
        negative_premises = (
            universal(("x", "y"), predicate("R", x, y)),
            universal(
                ("y", "z"),
                FirstOrderFormula(
                    operator="not", operands=(predicate("T", y, z),)
                ),
            ),
            universal(
                ("x", "z"),
                FirstOrderFormula(
                    operator="not", operands=(predicate("S", x, z),)
                ),
            ),
        )
        body = ("R(x,y)", "S(x,z)")
        head = "T(y,z)"
    else:
        seed_body = predicate("R", x, y)
        seed_head = predicate("T", x, y)
        guard_atom = {
            "diagonal": predicate("S", x, x),
            "reverse": predicate("S", y, x),
            "shared_edge": predicate("S", x, y),
        }[guard]
        target_body = (seed_body, guard_atom)
        target_head = seed_head
        negative_premises = (
            universal(("x", "y"), predicate("R", x, y)),
            universal(
                ("x", "y"),
                FirstOrderFormula(
                    operator="not", operands=(predicate("T", x, y),)
                ),
            ),
            universal(
                ("x", "y"),
                FirstOrderFormula(
                    operator="not", operands=(predicate("S", x, y),)
                ),
            ),
        )
        body = {
            "diagonal": ("R(x,y)", "S(x,x)"),
            "reverse": ("R(x,y)", "S(y,x)"),
            "shared_edge": ("R(x,y)", "S(x,y)"),
        }[guard]
        head = "T(x,y)"

    seed = universal(
        variable_names,
        FirstOrderFormula(
            operator="implies", operands=(seed_body, seed_head)
        ),
    )
    target = universal(
        variable_names,
        FirstOrderFormula(
            operator="implies",
            operands=(
                FirstOrderFormula(operator="and", operands=target_body),
                target_head,
            ),
        ),
    )
    negative = RelationPremiseContext(
        context_id=f"{task_id}-refinement",
        premises=negative_premises,
    )
    background_a = universal(
        ("x", "y"),
        FirstOrderFormula(
            operator="implies",
            operands=(predicate("S", x, y), predicate("S", x, y)),
        ),
    )
    background_b = universal(
        ("x", "y"),
        FirstOrderFormula(
            operator="implies",
            operands=(
                FirstOrderFormula(
                    operator="and",
                    operands=(predicate("S", x, y), predicate("R", x, y)),
                ),
                predicate("S", x, y),
            ),
        ),
    )
    background_blind = universal(
        ("x", "y"),
        FirstOrderFormula(
            operator="implies",
            operands=(
                FirstOrderFormula(
                    operator="and",
                    operands=(predicate("S", x, y), predicate("T", x, y)),
                ),
                predicate("S", x, y),
            ),
        ),
    )
    def bridge_premises(symbol: str, *, guarded: bool = False):
        bridge_atom = predicate(symbol, x, y)
        bridge_antecedent = seed_body
        if guarded:
            bridge_antecedent = FirstOrderFormula(
                operator="and",
                operands=(seed_body, guard_atom),
            )
        left = universal(
            ("x", "y"),
            FirstOrderFormula(
                operator="implies",
                operands=(bridge_antecedent, bridge_atom),
            ),
        )
        right = universal(
            variable_names,
            FirstOrderFormula(
                operator="implies", operands=(bridge_atom, seed_head)
            ),
        )
        return left, right

    training = (
        RelationPremiseContext(
            context_id=f"{task_id}-train-a",
            premises=bridge_premises("U") + (background_a,),
        ),
        RelationPremiseContext(
            context_id=f"{task_id}-train-b",
            premises=bridge_premises("V") + (background_b,),
        ),
    )
    blind = RelationPremiseContext(
        context_id=f"{task_id}-blind",
        premises=bridge_premises("W", guarded=True) + (background_blind,),
    )
    if any(
        target in context_item.premises or seed in context_item.premises
        for context_item in training + (blind,)
    ):
        raise RuntimeError("Seed/target rule leaked into a positive benchmark context.")
    return training, (negative,), (blind,), body, head, variable_names, seed, target


def main() -> None:
    one_atom_runs, one_metrics = repeated(
        "unguided_one_atom",
        lambda: induce_relational_horn_rules(
            TRAIN, REFINEMENT + BLIND, max_body_atoms=1, **BUDGETS
        ),
    )
    full_search_runs, full_metrics = repeated(
        "unguided_two_atom",
        lambda: induce_relational_horn_rules(
            TRAIN, REFINEMENT + BLIND, max_body_atoms=2, **BUDGETS
        ),
    )
    guided_runs, guided_metrics = repeated(
        "counterexample_guided",
        lambda: refine_relational_horn_rules_with_counterexamples(
            TRAIN, REFINEMENT, BLIND, **BUDGETS
        ),
    )
    one_atom = one_atom_runs[0]
    full_search = full_search_runs[0]
    guided = guided_runs[0]
    x, y = variable("x"), variable("y")
    core_blind_seed = forall(
        "x",
        forall(
            "y",
            FirstOrderFormula(
                operator="implies",
                operands=(predicate("R", x, y), predicate("S", y, x)),
            ),
        ),
    )
    core_blind_target = forall(
        "x",
        forall(
            "y",
            FirstOrderFormula(
                operator="implies",
                operands=(
                    FirstOrderFormula(
                        operator="and",
                        operands=(predicate("R", x, y), predicate("S", x, y)),
                    ),
                    predicate("S", y, x),
                ),
            ),
        ),
    )
    core_blind_seed_result = prove_first_order_entailment(
        BLIND[0].premises,
        core_blind_seed,
        max_resolution_steps=2_000,
        max_clauses=1_000,
        max_model_domain_size=2,
        max_model_interpretations=500,
        max_model_assignment_checks=8_000,
    )
    core_blind_target_result = prove_first_order_entailment(
        BLIND[0].premises,
        core_blind_target,
        max_resolution_steps=2_000,
        max_clauses=1_000,
        max_model_domain_size=2,
        max_model_interpretations=500,
        max_model_assignment_checks=8_000,
    )
    if (
        core_blind_seed_result.status != "not_entailed_verified"
        or core_blind_seed_result.model_verification is None
        or not core_blind_seed_result.model_verification.valid
        or core_blind_target_result.status != "entailed_verified"
    ):
        raise RuntimeError("Core blind holdout failed discriminating seed/target checks.")
    for runs in (one_atom_runs, full_search_runs, guided_runs):
        first_digest = runs[0].experiment_digest
        if any(item.experiment_digest != first_digest for item in runs[1:]):
            raise RuntimeError("Repeated runs produced non-deterministic experiment digests.")

    def contains_target(items) -> bool:
        return any(
            item.body_atoms == TARGET_BODY and item.head_atom == TARGET_HEAD
            for item in items
        )

    independent_structural_tasks = []
    for task_id, guard in (
        ("diagonal_guard", "diagonal"),
        ("reverse_edge_guard", "reverse"),
        ("shared_edge_guard", "shared_edge"),
        ("three_variable_path_join", "path_join"),
        ("three_variable_fork_join", "fork_join"),
    ):
        (
            task_train,
            task_refinement,
            task_blind,
            task_body,
            task_head,
            task_variable_pool,
            task_seed,
            task_target,
        ) = structured_case(task_id, guard)
        def run_structured_task(
            task_train=task_train,
            task_refinement=task_refinement,
            task_blind=task_blind,
            variable_pool=task_variable_pool,
        ):
            return refine_relational_horn_rules_with_counterexamples(
                task_train,
                task_refinement,
                task_blind,
                variable_pool=variable_pool,
                min_training_contexts=2,
                max_candidates=4_096,
                max_entailment_checks=128,
                max_resolution_steps=2_000,
                max_clauses=1_000,
                max_model_domain_size=2,
                max_model_interpretations=500,
                max_model_assignment_checks=8_000,
            )

        task_runs, task_metrics = repeated(task_id, run_structured_task)
        task_report = task_runs[0]
        task_digest = task_report.experiment_digest
        if any(item.experiment_digest != task_digest for item in task_runs[1:]):
            raise RuntimeError(
                f"{task_id} repeated runs produced non-deterministic digests."
            )
        blind_seed_result = prove_first_order_entailment(
            task_blind[0].premises,
            task_seed,
            max_resolution_steps=2_000,
            max_clauses=1_000,
            max_model_domain_size=2,
            max_model_interpretations=500,
            max_model_assignment_checks=8_000,
        )
        blind_target_result = prove_first_order_entailment(
            task_blind[0].premises,
            task_target,
            max_resolution_steps=2_000,
            max_clauses=1_000,
            max_model_domain_size=2,
            max_model_interpretations=500,
            max_model_assignment_checks=8_000,
        )
        if blind_seed_result.status != "not_entailed_verified":
            raise RuntimeError(
                f"{task_id} blind holdout did not independently refute its seed: "
                f"{blind_seed_result.status}"
            )
        if (
            blind_seed_result.model_verification is None
            or not blind_seed_result.model_verification.valid
        ):
            raise RuntimeError(f"{task_id} blind seed countermodel was not verified.")
        if blind_target_result.status != "entailed_verified":
            raise RuntimeError(
                f"{task_id} blind holdout did not verify its refined target: "
                f"{blind_target_result.status}"
            )
        discovered = next(
            (
                item
                for item in task_report.refined_candidates
                if item.body_atoms == task_body and item.head_atom == task_head
            ),
            None,
        )
        independent_structural_tasks.append(
            {
                **task_metrics,
                "target_rule": {"body": task_body, "head": task_head},
                "context_split": {
                    "training": [item.context_id for item in task_train],
                    "refinement": [item.context_id for item in task_refinement],
                    "blind_holdout": [item.context_id for item in task_blind],
                },
                "experiment_digest": task_digest,
                "candidate_shapes_examined": (
                    task_report.seed_candidates_examined
                    + task_report.refinement_candidates_examined
                ),
                "verified_counterexamples": task_report.verified_counterexamples,
                "refinement_traces": len(task_report.refinement_traces),
                "guided_generation_attempts": task_report.guided_generation_attempts,
                "guided_generation_unique_shapes": (
                    task_report.guided_generation_unique_shapes
                ),
                "target_discovered": discovered is not None,
                "target_blind_status": (
                    discovered.status if discovered is not None else "not_refined"
                ),
                "blind_seed_status": blind_seed_result.status,
                "blind_seed_countermodel_verified": (
                    blind_seed_result.model_verification.valid
                ),
                "blind_target_status": blind_target_result.status,
            }
        )

    output = {
        "schema_version": 12,
        "repetitions": REPETITIONS,
        "determinism_check": "all repeated experiment digests matched",
        "core_blind_discrimination": {
            "seed_status": core_blind_seed_result.status,
            "seed_countermodel_verified": (
                core_blind_seed_result.model_verification.valid
            ),
            "refined_target_status": core_blind_target_result.status,
        },
        "experiment": "synthetic_relational_horn_counterexample_refinement",
        "python": platform.python_version(),
        "target_rule": {"body": TARGET_BODY, "head": TARGET_HEAD},
        "context_split": {
            "training": [item.context_id for item in TRAIN],
            "refinement": [item.context_id for item in REFINEMENT],
            "blind_holdout": [item.context_id for item in BLIND],
        },
        "budgets_per_solver_call": BUDGETS,
        "independent_structural_tasks": independent_structural_tasks,
        "strategies": [
            {
                **one_metrics,
                "candidate_shapes_examined": one_atom.examined_candidates,
                "candidate_atom_templates": one_atom.candidate_atom_templates,
                "candidate_body_combinations_considered": one_atom.candidate_body_combinations_considered,
                "candidate_body_combinations_rejected_disconnected": (
                    one_atom.candidate_body_combinations_rejected_disconnected
                ),
                "candidate_head_pairs_considered": one_atom.candidate_head_pairs_considered,
                "candidate_shapes_emitted": one_atom.candidate_shapes_emitted,
                "training_entailment_checks": one_atom.training_entailment_checks,
                "training_support_resolution_steps": one_atom.training_support_resolution_steps,
                "training_support_model_search_interpretations": (
                    one_atom.training_support_model_search_interpretations
                ),
                "training_support_model_search_assignment_checks": (
                    one_atom.training_support_model_search_assignment_checks
                ),
                "training_support_model_verification_assignment_checks": (
                    one_atom.training_support_model_verification_assignment_checks
                ),
                "training_support_clausification_expression_nodes": (
                    one_atom.training_support_clausification_expression_nodes
                ),
                "training_support_clausification_recursive_calls": (
                    one_atom.training_support_clausification_recursive_calls
                ),
                "training_support_clausification_distribution_pairs": (
                    one_atom.training_support_clausification_distribution_pairs
                ),
                "training_support_clausification_normalization_calls": (
                    one_atom.training_support_clausification_normalization_calls
                ),
                "training_support_clausification_output_clauses": (
                    one_atom.training_support_clausification_output_clauses
                ),
                "training_support_clausification_output_literals": (
                    one_atom.training_support_clausification_output_literals
                ),
                "training_support_binary_resolution_unification_attempts": (
                    one_atom.training_support_binary_resolution_unification_attempts
                ),
                "training_support_subsumption_calls": (
                    one_atom.training_support_subsumption_calls
                ),
                "training_support_subsumption_literal_match_attempts": (
                    one_atom.training_support_subsumption_literal_match_attempts
                ),
                "holdout_resolution_steps": one_atom.holdout_resolution_steps,
                "holdout_model_assignment_checks": one_atom.holdout_model_assignment_checks,
                "accepted_candidates": one_atom.generated_candidates,
                "target_discovered": contains_target(one_atom.candidates),
                "target_blind_status": next(
                    (
                        item.status
                        for item in one_atom.candidates
                        if item.body_atoms == TARGET_BODY
                        and item.head_atom == TARGET_HEAD
                    ),
                    "not_in_grammar",
                ),
            },
            {
                **full_metrics,
                "candidate_shapes_examined": full_search.examined_candidates,
                "candidate_atom_templates": full_search.candidate_atom_templates,
                "candidate_body_combinations_considered": full_search.candidate_body_combinations_considered,
                "candidate_body_combinations_rejected_disconnected": (
                    full_search.candidate_body_combinations_rejected_disconnected
                ),
                "candidate_head_pairs_considered": full_search.candidate_head_pairs_considered,
                "candidate_shapes_emitted": full_search.candidate_shapes_emitted,
                "training_entailment_checks": full_search.training_entailment_checks,
                "training_support_resolution_steps": full_search.training_support_resolution_steps,
                "training_support_model_search_interpretations": (
                    full_search.training_support_model_search_interpretations
                ),
                "training_support_model_search_assignment_checks": (
                    full_search.training_support_model_search_assignment_checks
                ),
                "training_support_model_verification_assignment_checks": (
                    full_search.training_support_model_verification_assignment_checks
                ),
                "training_support_clausification_expression_nodes": (
                    full_search.training_support_clausification_expression_nodes
                ),
                "training_support_clausification_recursive_calls": (
                    full_search.training_support_clausification_recursive_calls
                ),
                "training_support_clausification_distribution_pairs": (
                    full_search.training_support_clausification_distribution_pairs
                ),
                "training_support_clausification_normalization_calls": (
                    full_search.training_support_clausification_normalization_calls
                ),
                "training_support_clausification_output_clauses": (
                    full_search.training_support_clausification_output_clauses
                ),
                "training_support_clausification_output_literals": (
                    full_search.training_support_clausification_output_literals
                ),
                "training_support_binary_resolution_unification_attempts": (
                    full_search.training_support_binary_resolution_unification_attempts
                ),
                "training_support_subsumption_calls": (
                    full_search.training_support_subsumption_calls
                ),
                "training_support_subsumption_literal_match_attempts": (
                    full_search.training_support_subsumption_literal_match_attempts
                ),
                "holdout_resolution_steps": full_search.holdout_resolution_steps,
                "holdout_model_assignment_checks": full_search.holdout_model_assignment_checks,
                "accepted_candidates": full_search.generated_candidates,
                "target_discovered": contains_target(full_search.candidates),
                "target_blind_status": next(
                    (
                        item.status
                        for item in full_search.candidates
                        if item.body_atoms == TARGET_BODY
                        and item.head_atom == TARGET_HEAD
                    ),
                    "not_in_grammar",
                ),
            },
            {
                **guided_metrics,
                "candidate_shapes_examined": (
                    guided.seed_candidates_examined
                    + guided.refinement_candidates_examined
                ),
                "seed_candidate_atom_templates": guided.seed_candidate_atom_templates,
                "seed_candidate_body_combinations_considered": guided.seed_candidate_body_combinations_considered,
                "seed_candidate_body_combinations_rejected_disconnected": (
                    guided.seed_candidate_body_combinations_rejected_disconnected
                ),
                "seed_candidate_head_pairs_considered": guided.seed_candidate_head_pairs_considered,
                "seed_candidate_shapes_emitted": guided.seed_candidate_shapes_emitted,
                "guided_generation_attempts": guided.guided_generation_attempts,
                "guided_generation_structural_rejections": guided.guided_generation_structural_rejections,
                "guided_generation_witness_atom_checks": guided.guided_generation_witness_atom_checks,
                "guided_generation_witness_blocked_attempts": guided.guided_generation_witness_blocked_attempts,
                "guided_generation_unique_shapes": guided.guided_generation_unique_shapes,
                "accepted_candidates": len(guided.refined_candidates),
                "training_entailment_checks": guided.training_entailment_checks,
                "training_support_resolution_steps": guided.training_support_resolution_steps,
                "training_support_model_search_interpretations": guided.training_support_model_search_interpretations,
                "training_support_model_search_assignment_checks": (
                    guided.training_support_model_search_assignment_checks
                ),
                "training_support_model_verification_assignment_checks": (
                    guided.training_support_model_verification_assignment_checks
                ),
                "training_support_clausification_expression_nodes": (
                    guided.training_support_clausification_expression_nodes
                ),
                "training_support_clausification_recursive_calls": (
                    guided.training_support_clausification_recursive_calls
                ),
                "training_support_clausification_distribution_pairs": (
                    guided.training_support_clausification_distribution_pairs
                ),
                "training_support_clausification_normalization_calls": (
                    guided.training_support_clausification_normalization_calls
                ),
                "training_support_clausification_output_clauses": (
                    guided.training_support_clausification_output_clauses
                ),
                "training_support_clausification_output_literals": (
                    guided.training_support_clausification_output_literals
                ),
                "training_support_binary_resolution_unification_attempts": (
                    guided.training_support_binary_resolution_unification_attempts
                ),
                "training_support_subsumption_calls": (
                    guided.training_support_subsumption_calls
                ),
                "training_support_subsumption_literal_match_attempts": (
                    guided.training_support_subsumption_literal_match_attempts
                ),
                "holdout_resolution_steps": guided.holdout_resolution_steps,
                "holdout_model_assignment_checks": guided.holdout_model_assignment_checks,
                "counterexample_replay_resolution_steps": (
                    guided.counterexample_replay_resolution_steps
                ),
                "counterexample_replay_model_search_interpretations": (
                    guided.counterexample_replay_model_search_interpretations
                ),
                "counterexample_replay_model_search_assignment_checks": (
                    guided.counterexample_replay_model_search_assignment_checks
                ),
                "counterexample_replay_model_verification_assignment_checks": (
                    guided.counterexample_replay_model_assignment_checks
                ),
                "verified_counterexamples": guided.verified_counterexamples,
                "refinement_traces": len(guided.refinement_traces),
                "target_discovered": contains_target(guided.refined_candidates),
                "target_blind_status": next(
                    (
                        item.status
                        for item in guided.refined_candidates
                        if item.body_atoms == TARGET_BODY
                        and item.head_atom == TARGET_HEAD
                    ),
                    "not_refined",
                ),
            },
        ],
        "interpretation_limits": [
            "Synthetic finite benchmark; not evidence of broad scientific superiority.",
            (
                "Proof-work counters include support-minimization resolution steps, "
                "finite-model interpretations and assignment checks, training entailment "
                "checks, holdout resolution and model verification, and CEGIS counterexample "
                "replay work. They are reported as separate primitive counts and are not "
                "dimensionally interchangeable."
            ),
            "Wall-clock timings are reported as median/min/max over repeated runs.",
            "The blind holdout is evaluated after candidate generation and does not guide refinement.",
            "Unknown is not counted as proof or successful discovery.",
            (
                "The diagonal-guard, reverse-edge-guard, shared-edge-guard, and "
                "three-variable path-join tasks are synthetic structural probes, "
                "not an external benchmark corpus."
            ),
        ],
    }
    print(json.dumps(output, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
