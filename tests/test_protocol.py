"""End-to-end protocol tests on the deterministic echo council."""

from __future__ import annotations

import time

import pytest

from model_council.domain.models import CouncilStatus
from model_council.engine import Council, DeliberationConfig
from model_council.engine.council import CouncilMember
from model_council.engine.protocol import (
    critique_prompt,
    parse_ballot,
    parse_confidence,
    parse_critique_sections,
    position_prompt,
    vote_prompt,
)
from model_council.engine.results import DeliberationResult
from model_council.providers.base import CompletionRequest, ModelProvider

ECHO_SPECS = ["echo:optimist", "echo:skeptic", "echo:pragmatist"]
QUESTION = "Should the team ship the feature on Friday?"


def _run(rounds: int = 1) -> DeliberationResult:
    council = Council.from_specs(ECHO_SPECS, config=DeliberationConfig(rounds=rounds))
    return council.deliberate(QUESTION)


class _ExplodingProvider(ModelProvider):
    name = "exploding"
    label = "always fails"
    default_model = "boom"

    def complete(self, request: CompletionRequest) -> str:
        raise RuntimeError("provider is down")


@pytest.fixture()
def exploding_registry():
    from model_council.providers import ProviderRegistry, register_provider

    register_provider(_ExplodingProvider)
    yield ProviderRegistry()
    PROVIDER_CLASSES_CLEANUP = "exploding"
    from model_council.providers import PROVIDER_CLASSES

    PROVIDER_CLASSES.pop(PROVIDER_CLASSES_CLEANUP, None)


def test_full_deliberation_completes():
    result = _run(rounds=1)
    assert result.status == CouncilStatus.COMPLETED
    assert len(result.positions) == 3
    assert len(result.critiques) == 6  # 3 critics x 2 targets
    assert len(result.revisions) == 3
    assert len(result.ballots) == 3
    assert all(ballot.counted for ballot in result.ballots)
    assert result.winner is not None
    assert 0.0 <= result.consensus_score <= 1.0
    assert result.rounds_completed == 1
    assert result.duration_ms >= 0
    assert result.errors == []


def test_positions_are_preserved_after_revision():
    result = _run(rounds=1)
    originals = {turn.member: turn.content for turn in result.positions}
    assert result.revisions, "echo council always produces revisions"
    for revision in result.revisions:
        assert originals[revision.member]  # original kept verbatim
        assert revision.revised is True


def test_pseudonyms_assigned_in_order():
    result = _run(rounds=0)
    pseudonyms = {turn.pseudonym for turn in result.positions}
    assert pseudonyms == {"Member A", "Member B", "Member C"}


def test_transcript_renders_all_phases():
    result = _run(rounds=1)
    markdown = result.transcript.render_markdown(result.question)
    assert "# MODEL-COUNCIL Deliberation Transcript" in markdown
    assert "## Phase: POSITION" in markdown
    assert "## Phase: CRITIQUE - Round 1" in markdown
    assert "## Phase: REVISE - Round 1" in markdown
    assert "## Phase: VOTE" in markdown


def test_zero_rounds_skips_critique_and_revision():
    result = _run(rounds=0)
    assert result.critiques == []
    assert result.revisions == []
    assert len(result.ballots) == 3
    assert result.rounds_completed == 0


def test_member_failure_degrades_to_partial(exploding_registry):
    members = [
        CouncilMember(name="Broken", provider="exploding"),
        CouncilMember(name="Optimist", provider="echo", model="optimist"),
        CouncilMember(name="Skeptic", provider="echo", model="skeptic"),
    ]
    council = Council(
        members=members,
        config=DeliberationConfig(rounds=1),
        registry=exploding_registry,
    )
    result = council.deliberate(QUESTION)
    assert result.status == CouncilStatus.PARTIAL
    assert len(result.errors) >= 1
    assert result.errors[0].member == "Broken"
    assert "provider call failed" in result.errors[0].error
    assert "provider is down" not in result.errors[0].error
    # Two surviving members cannot produce a positive Borda score.
    assert result.winner is None
    remaining = set(result.members) - {"Broken"}
    assert remaining


def test_all_members_failing_marks_failed(exploding_registry):
    members = [
        CouncilMember(name="Broken 1", provider="exploding"),
        CouncilMember(name="Broken 2", provider="exploding"),
    ]
    council = Council(
        members=members,
        config=DeliberationConfig(rounds=0),
        registry=exploding_registry,
    )
    result = council.deliberate(QUESTION)
    assert result.status == CouncilStatus.FAILED
    assert result.winner is None


def test_prompts_are_pseudonymised():
    answers = [("B", "Answer from B"), ("C", "Answer from C")]
    prompt = critique_prompt(QUESTION, answers)
    assert "[Member B]" in prompt
    assert "[Member C]" in prompt
    assert "optimist" not in prompt.lower()

    vote = vote_prompt(QUESTION, answers)
    assert "[Member B]" in vote
    assert "BALLOT:" in vote

    position = position_prompt(QUESTION)
    assert position.startswith("TASK: POSITION")


def test_parse_confidence():
    assert parse_confidence("stuff\nConfidence: 8/10") == 0.8
    assert parse_confidence("Confidence: 12/10") == 1.0
    assert parse_confidence("no confidence line") is None


def test_parse_ballot_dedupes_and_validates():
    letters = {"A": "Ann", "B": "Bob", "C": "Cid"}
    ranking, rationale = parse_ballot(
        "BALLOT: B, A, B, Q\nRATIONALE: quality first", letters
    )
    assert ranking == ["Bob", "Ann"]
    assert rationale == "quality first"

    ranking_empty, _ = parse_ballot("no ballot here", letters)
    assert ranking_empty == []


def test_parse_critique_sections():
    text = (
        "[Member B]\nStrengths: clear.\nWeaknesses: none noted.\n\n"
        "[Member C]\nStrengths: honest.\n\n"
        "KEY DISAGREEMENTS:\n- timing of the release\n- tail risk"
    )
    sections, axes = parse_critique_sections(text, {"B": "pB", "C": "pC"})
    assert set(sections) == {"B", "C"}
    assert "clear" in sections["B"]
    assert axes == ["timing of the release", "tail risk"]


def test_council_rejects_more_than_ten_members():
    with pytest.raises(ValueError, match="at most 10"):
        Council.from_specs(["echo:optimist"] * 11)


def test_duplicate_member_names_are_deduplicated():
    council = Council.from_specs(["echo:optimist", "echo:optimist"])
    names = [member.name for member in council.members]
    assert len(set(names)) == 2
    assert names[0] != names[1]


def test_council_requires_members_and_question():
    with pytest.raises(ValueError):
        Council.from_specs([])
    council = Council.from_specs(["echo:optimist"])
    with pytest.raises(ValueError):
        council.deliberate("hi")


def test_to_council_result_legacy_adapter():
    result = _run(rounds=1)
    legacy = result.to_council_result()
    assert legacy.council_id == result.council_id
    assert legacy.mode.value == "debate"
    assert legacy.status == CouncilStatus.COMPLETED
    assert legacy.responses
    assert legacy.disagreements


class _SlowProvider(ModelProvider):
    name = "slow"
    label = "deliberately slow test provider"
    default_model = "slow"

    def complete(self, request: CompletionRequest) -> str:
        time.sleep(0.25)
        return "late response that must be discarded"


def test_session_deadline_returns_without_waiting_for_slow_provider():
    from model_council.providers import ProviderRegistry, register_provider

    register_provider(_SlowProvider)
    try:
        registry = ProviderRegistry()
        council = Council(
            members=[
                CouncilMember(name="Slow", provider="slow"),
                CouncilMember(name="Fast one", provider="echo", model="optimist"),
                CouncilMember(name="Fast two", provider="echo", model="skeptic"),
            ],
            config=DeliberationConfig(
                rounds=0, timeout=5, max_duration_seconds=0.08
            ),
            registry=registry,
        )
        started = time.monotonic()
        result = council.deliberate(QUESTION)
        elapsed = time.monotonic() - started
        assert elapsed < 0.20
        assert result.deadline_exceeded is True
        assert result.status == CouncilStatus.PARTIAL
        assert any(
            error.member == "Slow" and "deadline" in error.error
            for error in result.errors
        )
        assert all(turn.member != "Slow" for turn in result.positions)
    finally:
        from model_council.providers import PROVIDER_CLASSES

        PROVIDER_CLASSES.pop("slow", None)


def test_protocol_transcript_records_reported_provider_telemetry():
    from model_council.providers import PROVIDER_CLASSES, register_provider
    from model_council.providers.completion import ProviderCompletion
    from model_council.providers.echo import EchoProvider

    class TelemetryEcho(EchoProvider):
        name = "telemetry-echo"
        label = "echo provider with deterministic test telemetry"
        default_model = "optimist"

        def complete_with_metadata(self, request):
            return ProviderCompletion(
                text=self.complete(request),
                input_tokens=23,
                output_tokens=11,
                request_id="fixture-request-23",
                finish_reason="stop",
                usage_source="provider_reported",
            )

    register_provider(TelemetryEcho)
    try:
        council = Council(
            members=[CouncilMember(name="Telemetry", provider="telemetry-echo")],
            config=DeliberationConfig(rounds=0),
        )
        result = council.deliberate(QUESTION)
    finally:
        PROVIDER_CLASSES.pop("telemetry-echo", None)

    position_event = next(
        event for event in result.transcript.events
        if event.actor == "Telemetry" and event.phase.value == "position"
    )
    assert position_event.meta["usage_source"] == "provider_reported"
    assert position_event.meta["usage_status"] == "complete"
    assert position_event.meta["input_tokens"] == "23"
    assert position_event.meta["output_tokens"] == "11"
    assert position_event.meta["provider_request_id"] == "fixture-request-23"
    assert position_event.meta["finish_reason"] == "stop"
    assert int(position_event.meta["provider_duration_ms"]) >= 0


def test_protocol_transcript_does_not_fabricate_usage_for_legacy_provider():
    result = _run(rounds=0)
    position_event = next(
        event for event in result.transcript.events
        if event.actor != "council" and event.phase.value == "position"
    )
    assert position_event.meta["usage_source"] == "unavailable"
    assert position_event.meta["usage_status"] == "unavailable"
    assert "input_tokens" not in position_event.meta
    assert "output_tokens" not in position_event.meta
    assert "provider_duration_ms" in position_event.meta


def test_protocol_persists_telemetry_for_each_completed_phase():
    from model_council.providers import PROVIDER_CLASSES, register_provider
    from model_council.providers.completion import ProviderCompletion
    from model_council.providers.echo import EchoProvider

    class PhaseTelemetryEcho(EchoProvider):
        name = "phase-telemetry-echo"
        label = "echo provider with deterministic phase telemetry"
        default_model = "optimist"

        def complete_with_metadata(self, request):
            return ProviderCompletion(
                text=self.complete(request),
                input_tokens=7,
                output_tokens=3,
                usage_source="provider_reported",
            )

    register_provider(PhaseTelemetryEcho)
    try:
        council = Council(
            members=[
                CouncilMember(name="Telemetry A", provider="phase-telemetry-echo"),
                CouncilMember(name="Telemetry B", provider="phase-telemetry-echo"),
            ],
            config=DeliberationConfig(rounds=1),
        )
        result = council.deliberate(QUESTION)
    finally:
        PROVIDER_CLASSES.pop("phase-telemetry-echo", None)

    member_events = [
        event for event in result.transcript.events
        if event.actor == "Telemetry A"
    ]
    phases = {event.phase.value for event in member_events}
    assert {"position", "critique", "revise", "vote"} <= phases
    for event in member_events:
        assert event.meta["usage_source"] == "provider_reported"
        assert event.meta["usage_status"] == "complete"
        assert event.meta["input_tokens"] == "7"
        assert event.meta["output_tokens"] == "3"
        assert int(event.meta["provider_duration_ms"]) >= 0



def test_revision_round_reports_actual_round_when_later_round_is_skipped(monkeypatch):
    from model_council.engine.protocol import ProtocolRunner

    council = Council.from_specs(
        ["echo:optimist", "echo:skeptic", "echo:pragmatist"],
        config=DeliberationConfig(rounds=2),
    )
    runner = ProtocolRunner(council.members, config=council.config)

    def leave_one_active(question, round_number, transcript, errors):
        if round_number == 1:
            runner.members[0].failed = True
            runner.members[1].failed = True
        return [], []

    monkeypatch.setattr(runner, "_run_critique", leave_one_active)
    result = runner.run(QUESTION)

    assert result.rounds_completed == 1
    assert len(result.revisions) == 1
    assert result.revisions[0].member == "Pragmatist"
    assert result.revisions[0].round_number == 1


@pytest.mark.parametrize(
    "weight",
    [
        0,
        -1,
        float("nan"),
        float("inf"),
        float("-inf"),
        True,
        "1",
        pytest.param(1 << 10000, id="oversized-int"),
    ],
)
def test_council_rejects_non_positive_or_non_finite_weights(weight):
    with pytest.raises(ValueError, match="finite and positive"):
        CouncilMember(name="Invalid", provider="echo", weight=weight)


@pytest.mark.parametrize("weight", [0.1, 1, 2.5])
def test_council_member_accepts_valid_weight(weight):
    member = CouncilMember(name="Weighted", provider="echo", weight=weight)
    assert member.weight == weight
