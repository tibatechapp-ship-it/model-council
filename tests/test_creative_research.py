"""Tests for governed creative research and experiment assessment."""

import pytest

from model_council.engine.creative_research import (
    ExperimentDecision,
    ExperimentEvidence,
    ExperimentProposal,
    MetricComparison,
    MetricDirection,
    PlaybookVersion,
    SandboxProfile,
    approve_playbook,
    assess_experiment,
    rank_experiment_portfolio,
)


def proposal(**overrides):
    values = {
        "proposal_id": "idea-001",
        "title": "Try an alternate proof search",
        "question": "Can strategy B reduce proof search steps?",
        "hypothesis": "A heuristic ordering reduces median steps.",
        "success_criteria": ("Improve median steps by at least 5%.",),
        "allowed_capabilities": (
            "read_project_snapshot",
            "run_tests",
            "run_benchmarks",
        ),
    }
    values.update(overrides)
    return ExperimentProposal(**values)


def evidence(**overrides):
    values = {
        "run_id": "run-001",
        "proposal_id": "idea-001",
        "code_revision": "abcdef0123456",
        "benchmark_suite": "hidden-proof-suite-v1",
        "metrics": (
            MetricComparison(
                name="median_steps",
                baseline=100,
                candidate=90,
                direction=MetricDirection.MINIMIZE,
                minimum_improvement=5,
            ),
        ),
        "sample_count": 50,
        "reproducible": True,
        "independent_verification_passed": True,
        "verifier_revision": "123456789abcd",
    }
    values.update(overrides)
    return ExperimentEvidence(**values)


def test_proposal_defaults_to_pure_sandbox_and_human_approval():
    result = proposal()
    assert result.sandbox == SandboxProfile.PURE
    assert result.requires_human_approval
    assert not result.network_access


@pytest.mark.parametrize(
    "overrides",
    [
        {"secret_access": True},
        {"host_execution": True},
        {"requires_human_approval": False},
        {"network_access": True},
    ],
)
def test_proposal_rejects_unsafe_or_unreviewed_capabilities(overrides):
    with pytest.raises(ValueError):
        proposal(**overrides)


def test_network_requires_explicit_restricted_network_profile():
    result = proposal(
        network_access=True,
        sandbox=SandboxProfile.CONTAINER_RESTRICTED_NETWORK,
    )
    assert result.network_access


def test_successful_experiment_is_only_eligible_for_human_review():
    result = assess_experiment(evidence())
    assert result.decision == ExperimentDecision.ACCEPTED_FOR_REVIEW
    assert result.eligible_for_human_review


def test_failed_independent_verification_is_inconclusive():
    result = assess_experiment(
        evidence(independent_verification_passed=False, verifier_revision=None)
    )
    assert result.decision == ExperimentDecision.INCONCLUSIVE
    assert not result.eligible_for_human_review


def test_non_reproducible_experiment_is_inconclusive():
    result = assess_experiment(evidence(reproducible=False))
    assert result.decision == ExperimentDecision.INCONCLUSIVE


def test_metric_regression_rejects_candidate():
    result = assess_experiment(
        evidence(
            metrics=(
                MetricComparison(
                    name="accuracy",
                    baseline=0.9,
                    candidate=0.8,
                    direction=MetricDirection.MAXIMIZE,
                ),
            )
        )
    )
    assert result.decision == ExperimentDecision.REJECTED
    assert not result.eligible_for_human_review


def test_failure_notes_block_promotion_even_when_metrics_improve():
    result = assess_experiment(evidence(failure_notes=("Timeout on case 17",)))
    assert result.decision == ExperimentDecision.REJECTED
    assert not result.eligible_for_human_review


def test_passing_independent_verifier_requires_verifier_revision():
    with pytest.raises(ValueError, match="requires its revision"):
        evidence(verifier_revision=None)


def test_playbook_cannot_be_created_without_accepted_evidence():
    rejected = assess_experiment(evidence(reproducible=False))
    with pytest.raises(ValueError, match="accepted evidence"):
        PlaybookVersion(
            playbook_id="math-default",
            version=1,
            task_profile="propositional-proofs",
            strategy="Use strategy B",
            source_run_ids=("run-001",),
            assessment=rejected,
        )


def test_playbook_requires_explicit_auditable_human_approval():
    assessment = assess_experiment(evidence())
    candidate = PlaybookVersion(
        playbook_id="math-default",
        version=2,
        task_profile="propositional-proofs",
        strategy="Try strategy B before strategy A.",
        source_run_ids=("run-001",),
        assessment=assessment,
    )
    assert not candidate.human_approved
    with pytest.raises(ValueError, match="reviewer"):
        approve_playbook(candidate, reviewer_id=" ")
    approved = approve_playbook(candidate, reviewer_id="reviewer-42")
    assert approved.human_approved
    assert approved.approved_by == "reviewer-42"
    assert not candidate.human_approved


def test_non_finite_metric_values_are_rejected():
    with pytest.raises(ValueError):
        MetricComparison(
            name="unstable",
            baseline=float("nan"),
            candidate=1.0,
            direction=MetricDirection.MAXIMIZE,
        )


def test_duplicate_metric_names_are_rejected():
    metric = MetricComparison(
        name="accuracy",
        baseline=0.8,
        candidate=0.9,
        direction=MetricDirection.MAXIMIZE,
    )
    with pytest.raises(ValueError, match="unique"):
        evidence(metrics=(metric, metric))


def test_playbook_must_reference_the_assessed_run():
    assessment = assess_experiment(evidence())
    with pytest.raises(ValueError, match="assessed evidence run"):
        PlaybookVersion(
            playbook_id="math-default",
            version=1,
            task_profile="proofs",
            strategy="Use a new search ordering.",
            source_run_ids=("other-run",),
            assessment=assessment,
        )


def test_portfolio_ranking_preserves_pareto_tradeoffs():
    fast = evidence(
        run_id="fast",
        metrics=(
            MetricComparison(
                name="latency_ms",
                baseline=100,
                candidate=50,
                direction=MetricDirection.MINIMIZE,
            ),
            MetricComparison(
                name="accuracy",
                baseline=0.8,
                candidate=0.85,
                direction=MetricDirection.MAXIMIZE,
            ),
        ),
    )
    accurate = evidence(
        run_id="accurate",
        metrics=(
            MetricComparison(
                name="latency_ms",
                baseline=100,
                candidate=80,
                direction=MetricDirection.MINIMIZE,
            ),
            MetricComparison(
                name="accuracy",
                baseline=0.8,
                candidate=0.95,
                direction=MetricDirection.MAXIMIZE,
            ),
        ),
    )
    dominated = evidence(
        run_id="dominated",
        metrics=(
            MetricComparison(
                name="latency_ms",
                baseline=100,
                candidate=90,
                direction=MetricDirection.MINIMIZE,
            ),
            MetricComparison(
                name="accuracy",
                baseline=0.8,
                candidate=0.82,
                direction=MetricDirection.MAXIMIZE,
            ),
        ),
    )
    result = rank_experiment_portfolio((fast, accurate, dominated))
    assert set(result.frontier_run_ids) == {"fast", "accurate"}
    assert result.dominated_run_ids == ("dominated",)
    assert result.excluded_run_ids == ()


def test_portfolio_excludes_unverified_candidates():
    valid = evidence(run_id="valid")
    unverified = evidence(
        run_id="unverified",
        independent_verification_passed=False,
        verifier_revision=None,
    )
    result = rank_experiment_portfolio((valid, unverified))
    assert result.frontier_run_ids == ("valid",)
    assert result.excluded_run_ids == ("unverified",)


def test_portfolio_requires_same_benchmark_suite():
    first = evidence(run_id="first")
    second = evidence(run_id="second", benchmark_suite="different-suite")
    with pytest.raises(ValueError, match="same benchmark suite"):
        rank_experiment_portfolio((first, second))


def test_portfolio_rejects_duplicate_run_ids():
    first = evidence(run_id="duplicate")
    second = evidence(run_id="duplicate")
    with pytest.raises(ValueError, match="unique"):
        rank_experiment_portfolio((first, second))


def test_proposal_rejects_unknown_capability():
    with pytest.raises(ValueError, match="unknown capability"):
        proposal(allowed_capabilities=("run_shell",))


def test_proposal_rejects_duplicate_capabilities():
    with pytest.raises(ValueError, match="must be unique"):
        proposal(allowed_capabilities=("run_tests", "run_tests"))
