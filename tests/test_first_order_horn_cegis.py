"""Tests for counterexample-guided relational Horn refinement."""

from model_council.engine.first_order_cross_context_generalization import (
    RelationPremiseContext,
)
from model_council.engine.first_order_horn_cegis import (
    _counterexample_assignment,
    refine_relational_horn_rules_with_counterexamples,
)
from model_council.engine.first_order_horn_rule_induction import (
    HornRuleCandidate,
    generate_relational_horn_candidate_shapes,
)
from model_council.engine.first_order_logic import (
    FirstOrderFormula,
    forall,
    predicate,
    variable,
)
from model_council.engine.first_order_model_finder import (
    FiniteFunctionInterpretation,
    FiniteModelCertificate,
    FiniteModelVerification,
)
from model_council.engine.first_order_resolution_search import (
    FirstOrderEntailmentResult,
    prove_first_order_entailment,
)


def _context(context_id: str, *, counterexample: bool = False):
    x, y = variable("x"), variable("y")
    seed_rule = forall(
        "x",
        forall(
            "y",
            FirstOrderFormula(
                operator="implies",
                operands=(predicate("R", x, y), predicate("S", y, x)),
            ),
        ),
    )
    refined_rule = forall(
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
    if not counterexample:
        bridge_symbol = {
            "train-a": "U",
            "train-b": "V",
        }.get(context_id, "W")
        bridge_atom = predicate(bridge_symbol, x, y)
        bridge_antecedent = predicate("R", x, y)
        if context_id.startswith("blind"):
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
        assert seed_rule not in premises
        assert refined_rule not in premises
    else:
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
    return RelationPremiseContext(context_id=context_id, premises=premises)


def _run(blind_context):
    return refine_relational_horn_rules_with_counterexamples(
        training_contexts=(_context("train-a"), _context("train-b")),
        refinement_contexts=(
            _context("refine-negative", counterexample=True),
        ),
        blind_holdout_contexts=(blind_context,),
        variable_pool=("x", "y"),
        max_candidates=256,
        max_resolution_steps=2_000,
        max_clauses=1_000,
        max_model_domain_size=2,
        max_model_interpretations=500,
        max_model_assignment_checks=8_000,
    )


def test_blind_holdout_distinguishes_refinement_from_seed():
    blind = _context("blind-discriminating")
    x, y = variable("x"), variable("y")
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
    refined = forall(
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
    kwargs = {
        "max_resolution_steps": 2_000,
        "max_clauses": 1_000,
        "max_model_domain_size": 2,
        "max_model_interpretations": 500,
        "max_model_assignment_checks": 8_000,
    }
    seed_result = prove_first_order_entailment(blind.premises, seed, **kwargs)
    refined_result = prove_first_order_entailment(blind.premises, refined, **kwargs)
    assert seed_result.status == "not_entailed_verified"
    assert seed_result.model_certificate is not None
    assert seed_result.model_verification is not None
    assert seed_result.model_verification.valid
    assert refined_result.status == "entailed_verified"
    report = _run(blind)
    assert any(
        candidate.body_atoms == ("R(x,y)", "S(x,y)")
        and candidate.status == "held_out_verified"
        for candidate in report.refined_candidates
    )


def test_verified_counterexample_guides_body_atom_refinement():
    report = _run(_context("blind-a"))
    exhaustive_shape_count = len(
        generate_relational_horn_candidate_shapes(
            (_context("train-a"), _context("train-b")),
            variable_pool=("x", "y"),
            max_body_atoms=2,
            max_candidates=256,
        )
    )
    assert 0 < report.refinement_candidates_examined < exhaustive_shape_count
    assert report.verified_counterexamples == 4
    assert report.seed_candidate_atom_templates > 0
    assert report.seed_candidate_shapes_emitted == report.seed_candidates_examined
    assert report.guided_generation_attempts > 0
    assert report.guided_generation_witness_atom_checks > 0
    assert report.guided_generation_witness_blocked_attempts > 0
    assert report.guided_generation_unique_shapes == report.refinement_candidates_examined
    assert report.training_entailment_checks > 0
    assert report.training_support_resolution_steps > 0
    assert report.training_support_model_search_interpretations > 0
    assert report.training_support_model_search_assignment_checks > 0
    assert report.training_support_model_verification_assignment_checks > 0
    assert report.training_support_clausification_expression_nodes > 0
    assert report.training_support_clausification_recursive_calls > 0
    assert report.training_support_clausification_output_clauses > 0
    assert report.training_support_clausification_output_literals > 0
    assert report.training_support_binary_resolution_unification_attempts > 0
    assert report.training_support_subsumption_calls > 0
    assert report.training_support_subsumption_literal_match_attempts > 0
    assert report.holdout_resolution_steps > 0
    assert report.holdout_model_assignment_checks > 0
    assert report.counterexample_replay_resolution_steps >= 0
    assert report.counterexample_replay_model_search_interpretations > 0
    assert report.counterexample_replay_model_search_assignment_checks > 0
    assert report.counterexample_replay_model_assignment_checks > 0
    refined = next(
        item
        for item in report.refined_candidates
        if item.body_atoms == ("R(x,y)", "S(x,y)")
        and item.head_atom == "S(y,x)"
    )
    assert refined.status == "held_out_verified"
    assert tuple(item.context_id for item in refined.holdout_evidence) == (
        "blind-a",
    )
    assert any(
        trace.counterexample_context_id == "refine-negative"
        and trace.refined_candidate_digest == refined.conjecture_digest
        and trace.added_body_atom == "S(x,y)"
        and trace.witness_assignment
        and trace.witness_domain_size >= 1
        and trace.added_atom_truth_at_witness is False
        for trace in report.refinement_traces
    )


def test_blind_holdout_is_reported_but_never_becomes_a_refinement_source():
    report = _run(_context("blind-negative", counterexample=True))
    assert report.refinement_traces
    assert all(
        trace.counterexample_context_id == "refine-negative"
        for trace in report.refinement_traces
    )
    matching = next(
        item
        for item in report.refined_candidates
        if item.body_atoms == ("R(x,y)", "S(x,y)")
        and item.head_atom == "S(y,x)"
    )
    assert matching.status == "held_out_verified"
    assert tuple(item.context_id for item in matching.holdout_evidence) == (
        "blind-negative",
    )




def test_blind_holdout_changes_cannot_change_refinement_decisions():
    positive = _run(_context("blind-a"))
    negative = _run(_context("blind-negative", counterexample=True))

    assert positive.seed_candidates_examined == negative.seed_candidates_examined
    assert (
        positive.refinement_candidates_examined
        == negative.refinement_candidates_examined
    )
    assert positive.refinement_traces == negative.refinement_traces
    assert {
        item.conjecture_digest for item in positive.refined_candidates
    } == {
        item.conjecture_digest for item in negative.refined_candidates
    }
    assert all(
        evidence.context_id == "blind-a"
        for candidate in positive.refined_candidates
        for evidence in candidate.holdout_evidence
    )
    assert all(
        evidence.context_id == "blind-negative"
        for candidate in negative.refined_candidates
        for evidence in candidate.holdout_evidence
    )


def test_dependent_skolem_function_is_rejected_with_structured_diagnostic():
    candidate = HornRuleCandidate.model_construct(
        rule_id="candidate",
        body_atoms=("R(x)",),
        head_atom="S(x)",
        variables=("x",),
        conjecture_digest="a" * 64,
        training_supports=(),
        holdout_evidence=(),
        status="held_out_refuted",
        assurance="test fixture",
    )
    model = FiniteModelCertificate(
        input_digest="b" * 64,
        domain_size=2,
        functions=(
            FiniteFunctionInterpretation(
                symbol="skolem_0",
                arity=1,
                values=(0, 1),
            ),
        ),
        predicates=(),
    )
    outcome = FirstOrderEntailmentResult.model_construct(
        status="not_entailed_verified",
        model_certificate=model,
        model_verification=FiniteModelVerification(
            valid=True,
            checked_clauses=1,
            checked_assignments=2,
            reason="synthetic verified fixture",
        ),
        standardized_variable_bindings=(("v_0", "x"),),
        skolem_bindings=(("skolem_0", "v_0"),),
        skolem_dependencies=(("skolem_0", ("v_1",)),),
    )

    assignment, rejection = _counterexample_assignment(
        candidate, outcome, context_id="dependent-skolem-context"
    )

    assert assignment is None
    assert rejection is not None
    assert rejection.candidate_digest == candidate.conjecture_digest
    assert rejection.context_id == "dependent-skolem-context"
    assert rejection.reason == (
        "dependent_skolem_function_not_supported_for_rule_witness"
    )
    assert rejection.skolem_symbol == "skolem_0"
    assert rejection.dependency_variables == ("v_1",)
    assert rejection.expected_arity == rejection.actual_arity == 1


def test_cegis_handles_independently_shaped_guard_and_join_refinements():
    x, y = variable("x"), variable("y")

    def universal(names, formula):
        for name in reversed(names):
            formula = forall(name, formula)
        return formula

    cases = (
        (
            "diagonal-guard",
            universal(
                ("x", "y"),
                FirstOrderFormula(
                    operator="implies",
                    operands=(predicate("R", x, y), predicate("T", x, y)),
                ),
            ),
            universal(
                ("x", "y"),
                FirstOrderFormula(
                    operator="implies",
                    operands=(
                        FirstOrderFormula(
                            operator="and",
                            operands=(predicate("R", x, y), predicate("S", x, x)),
                        ),
                        predicate("T", x, y),
                    ),
                ),
            ),
            ("R(x,y)", "S(x,x)"),
            "T(x,y)",
        ),
        (
            "reverse-edge-guard",
            universal(
                ("x", "y"),
                FirstOrderFormula(
                    operator="implies",
                    operands=(predicate("R", x, y), predicate("T", x, y)),
                ),
            ),
            universal(
                ("x", "y"),
                FirstOrderFormula(
                    operator="implies",
                    operands=(
                        FirstOrderFormula(
                            operator="and",
                            operands=(predicate("R", x, y), predicate("S", y, x)),
                        ),
                        predicate("T", x, y),
                    ),
                ),
            ),
            ("R(x,y)", "S(y,x)"),
            "T(x,y)",
        ),
        (
            "shared-edge-guard",
            universal(
                ("x", "y"),
                FirstOrderFormula(
                    operator="implies",
                    operands=(predicate("R", x, y), predicate("T", x, y)),
                ),
            ),
            universal(
                ("x", "y"),
                FirstOrderFormula(
                    operator="implies",
                    operands=(
                        FirstOrderFormula(
                            operator="and",
                            operands=(predicate("R", x, y), predicate("S", x, y)),
                        ),
                        predicate("T", x, y),
                    ),
                ),
            ),
            ("R(x,y)", "S(x,y)"),
            "T(x,y)",
        ),
    )

    for task_id, seed_rule, target_rule, expected_body, expected_head in cases:
        negative_context = RelationPremiseContext(
            context_id=f"{task_id}-refinement",
            premises=(
                universal(
                    ("x", "y"),
                    predicate("R", x, y),
                ),
                universal(
                    ("x", "y", "z"),
                    FirstOrderFormula(
                        operator="not",
                        operands=(predicate("T", x, y),),
                    ),
                ),
                universal(
                    ("x", "y"),
                    FirstOrderFormula(
                        operator="not",
                        operands=(predicate("S", x, y),),
                    ),
                ),
            ),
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
        def bridge_premises(symbol):
            bridge_atom = predicate(symbol, x, y)
            left = universal(
                ("x", "y"),
                FirstOrderFormula(
                    operator="implies",
                    operands=(predicate("R", x, y), bridge_atom),
                ),
            )
            right = universal(
                ("x", "y"),
                FirstOrderFormula(
                    operator="implies",
                    operands=(bridge_atom, predicate("T", x, y)),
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
            premises=bridge_premises("W") + (background_blind,),
        )
        assert all(
            seed_rule not in context_item.premises
            and target_rule not in context_item.premises
            for context_item in training + (blind,)
        )

        report = refine_relational_horn_rules_with_counterexamples(
            training_contexts=training,
            refinement_contexts=(negative_context,),
            blind_holdout_contexts=(blind,),
            variable_pool=("x", "y"),
            max_candidates=512,
            max_resolution_steps=2_000,
            max_clauses=1_000,
            max_model_domain_size=2,
            max_model_interpretations=500,
            max_model_assignment_checks=8_000,
        )

        target = next(
            item
            for item in report.refined_candidates
            if item.body_atoms == expected_body
            and item.head_atom == expected_head
        )
        assert target.status == "held_out_verified"
        assert report.verified_counterexamples > 0
        assert any(
            trace.refined_candidate_digest == target.conjecture_digest
            and trace.added_body_atom == expected_body[1]
            and trace.added_atom_truth_at_witness is False
            for trace in report.refinement_traces
        )


def test_cegis_refines_three_variable_path_join():
    x, y, z = variable("x"), variable("y"), variable("z")

    def universal(names, formula):
        for name in reversed(names):
            formula = forall(name, formula)
        return formula

    seed = universal(
        ("x", "y", "z"),
        FirstOrderFormula(
            operator="implies",
            operands=(predicate("R", x, y), predicate("T", x, z)),
        ),
    )
    target = universal(
        ("x", "y", "z"),
        FirstOrderFormula(
            operator="implies",
            operands=(
                FirstOrderFormula(
                    operator="and",
                    operands=(predicate("R", x, y), predicate("S", y, z)),
                ),
                predicate("T", x, z),
            ),
        ),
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
    def bridge_premises(symbol):
        bridge_atom = predicate(symbol, x, y)
        left = universal(
            ("x", "y"),
            FirstOrderFormula(
                operator="implies",
                operands=(predicate("R", x, y), bridge_atom),
            ),
        )
        right = universal(
            ("x", "y", "z"),
            FirstOrderFormula(
                operator="implies",
                operands=(bridge_atom, predicate("T", x, z)),
            ),
        )
        return left, right

    training = (
        RelationPremiseContext(
            context_id="path-join-train-a",
            premises=bridge_premises("U") + (background_a,),
        ),
        RelationPremiseContext(
            context_id="path-join-train-b",
            premises=bridge_premises("V") + (background_b,),
        ),
    )
    refinement = RelationPremiseContext(
        context_id="path-join-refinement",
        premises=(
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
        ),
    )
    blind = RelationPremiseContext(
        context_id="path-join-blind", premises=bridge_premises("W") + (background_blind,)
    )
    assert all(
        seed not in context_item.premises
        and target not in context_item.premises
        for context_item in training + (blind,)
    )

    report = refine_relational_horn_rules_with_counterexamples(
        training_contexts=training,
        refinement_contexts=(refinement,),
        blind_holdout_contexts=(blind,),
        variable_pool=("x", "y", "z"),
        max_candidates=4_096,
        max_resolution_steps=2_000,
        max_clauses=1_000,
        max_model_domain_size=2,
        max_model_interpretations=500,
        max_model_assignment_checks=8_000,
    )

    candidate = next(
        item
        for item in report.refined_candidates
        if item.body_atoms == ("R(x,y)", "S(y,z)")
        and item.head_atom == "T(x,z)"
    )
    assert candidate.status == "held_out_verified"
    assert report.verified_counterexamples > 0
    assert any(
        trace.refined_candidate_digest == candidate.conjecture_digest
        and trace.added_body_atom == "S(y,z)"
        and trace.added_atom_truth_at_witness is False
        for trace in report.refinement_traces
    )


def test_cegis_refines_three_variable_fork_join():
    x, y, z = variable("x"), variable("y"), variable("z")

    def universal(names, formula):
        for name in reversed(names):
            formula = forall(name, formula)
        return formula

    seed = universal(
        ("x", "y", "z"),
        FirstOrderFormula(
            operator="implies",
            operands=(predicate("R", x, y), predicate("T", y, z)),
        ),
    )
    target = universal(
        ("x", "y", "z"),
        FirstOrderFormula(
            operator="implies",
            operands=(
                FirstOrderFormula(
                    operator="and",
                    operands=(predicate("R", x, y), predicate("S", x, z)),
                ),
                predicate("T", y, z),
            ),
        ),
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
    def bridge_premises(symbol):
        bridge_atom = predicate(symbol, x, y)
        left = universal(
            ("x", "y"),
            FirstOrderFormula(
                operator="implies",
                operands=(predicate("R", x, y), bridge_atom),
            ),
        )
        right = universal(
            ("x", "y", "z"),
            FirstOrderFormula(
                operator="implies",
                operands=(bridge_atom, predicate("T", y, z)),
            ),
        )
        return left, right

    training = (
        RelationPremiseContext(
            context_id="fork-join-train-a",
            premises=bridge_premises("U") + (background_a,),
        ),
        RelationPremiseContext(
            context_id="fork-join-train-b",
            premises=bridge_premises("V") + (background_b,),
        ),
    )
    refinement = RelationPremiseContext(
        context_id="fork-join-refinement",
        premises=(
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
        ),
    )
    blind = RelationPremiseContext(
        context_id="fork-join-blind", premises=bridge_premises("W") + (background_blind,)
    )
    assert all(
        seed not in context_item.premises
        and target not in context_item.premises
        for context_item in training + (blind,)
    )

    report = refine_relational_horn_rules_with_counterexamples(
        training_contexts=training,
        refinement_contexts=(refinement,),
        blind_holdout_contexts=(blind,),
        variable_pool=("x", "y", "z"),
        max_candidates=4_096,
        max_resolution_steps=2_000,
        max_clauses=1_000,
        max_model_domain_size=2,
        max_model_interpretations=500,
        max_model_assignment_checks=8_000,
    )

    candidate = next(
        item
        for item in report.refined_candidates
        if item.body_atoms == ("R(x,y)", "S(x,z)")
        and item.head_atom == "T(y,z)"
    )
    assert candidate.status == "held_out_verified"
    assert report.verified_counterexamples > 0
    assert any(
        trace.refined_candidate_digest == candidate.conjecture_digest
        and trace.added_body_atom == "S(x,z)"
        and trace.added_atom_truth_at_witness is False
        for trace in report.refinement_traces
    )
