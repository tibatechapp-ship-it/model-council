"""Tests for weighted Borda voting and tie-breaking."""

from __future__ import annotations

import math

import pytest

from model_council.engine.voting import Ballot, tally_votes


def _ballots() -> list[Ballot]:
    return [
        Ballot(voter="A", ranking=["B", "C"], rationale="r"),
        Ballot(voter="B", ranking=["A", "C"], rationale="r"),
        Ballot(voter="C", ranking=["A", "B"], rationale="r"),
    ]


def _tally(ballots: list[Ballot], **kwargs):
    defaults = {
        "member_order": ["A", "B", "C"],
        "member_weights": {"A": 1.0, "B": 1.0, "C": 1.0},
    }
    defaults.update(kwargs)
    return tally_votes(ballots, **defaults)


def test_borda_points_basic():
    tally = _tally(_ballots())
    assert tally.points == {"A": 2.0, "B": 1.0, "C": 0.0}
    assert tally.winner == "A"
    assert tally.tie_broken is False
    assert tally.ignored_ballots == 0


def test_weights_multiply_voter_points():
    tally = _tally(
        [
            Ballot(voter="A", ranking=["B", "C"]),
            Ballot(voter="B", ranking=["A", "C"]),
            Ballot(voter="C", ranking=["A", "B"]),
        ],
        member_weights={"A": 1.0, "B": 3.0, "C": 1.0},
    )
    assert tally.weighted_points["A"] == 4.0
    assert tally.winner == "A"


def test_invalid_and_self_candidates_are_filtered_before_positions():
    tally = _tally([Ballot(voter="A", ranking=["A", "UNKNOWN", "B"])])
    assert tally.points == {"A": 0.0, "B": 1.0, "C": 0.0}
    assert tally.weighted_points["B"] == 1.0


def test_duplicate_candidates_are_counted_once_and_do_not_shift_positions():
    tally = _tally([Ballot(voter="A", ranking=["B", "B", "UNKNOWN", "C"])])
    assert tally.points == {"A": 0.0, "B": 1.0, "C": 0.0}


def test_unknown_voter_ballot_is_ignored():
    tally = _tally([Ballot(voter="UNKNOWN", ranking=["A", "B"])])
    assert tally.ignored_ballots == 1
    assert tally.points == {"A": 0.0, "B": 0.0, "C": 0.0}
    assert tally.winner is None


@pytest.mark.parametrize("weight", [-1.0, math.nan, math.inf, -math.inf])
def test_invalid_member_weights_are_rejected(weight):
    with pytest.raises(ValueError, match="finite and non-negative"):
        _tally([], member_weights={"A": weight})


def test_duplicate_member_order_is_rejected():
    with pytest.raises(ValueError, match="unique"):
        _tally([], member_order=["A", "A", "B"])


def test_two_member_council_has_no_winner():
    tally = _tally(
        [
            Ballot(voter="A", ranking=["B"]),
            Ballot(voter="B", ranking=["A"]),
        ],
        member_order=["A", "B"],
        member_weights={"A": 1.0, "B": 1.0},
        final_answers={"A": "identical answer text", "B": "identical answer text"},
    )
    assert tally.points == {"A": 0.0, "B": 0.0}
    assert tally.winner is None
    assert tally.tie_broken is False
    assert "at least three" in (tally.decision_note or "")


def test_zero_point_ballots_do_not_create_a_winner():
    tally = _tally([Ballot(voter="A", ranking=[])])
    assert tally.winner is None
    assert "no positive" in (tally.decision_note or "")


def test_uncounted_ballots_are_ignored():
    tally = _tally([Ballot(voter="A", ranking=[], counted=False, note="junk")])
    assert tally.winner is None
    assert tally.ignored_ballots == 1


def test_consensus_breaks_a_positive_score_tie_deterministically():
    finals = {
        "A": "alpha beta gamma",
        "B": "alpha beta delta",
        "C": "alpha beta gamma epsilon",
    }
    ballots = [
        Ballot(voter="A", ranking=["B", "C"]),
        Ballot(voter="B", ranking=["A", "C"]),
    ]
    tally = _tally(
        ballots,
        member_weights={"A": 1.0, "B": 1.0, "C": 0.0},
        final_answers=finals,
        tie_break_by_consensus=True,
    )
    assert tally.points["A"] == tally.points["B"] == 1.0
    assert tally.winner == "A"
    assert tally.tie_broken is True


def test_consensus_tie_falls_back_to_stable_member_order():
    finals = {"A": "same text", "B": "same text", "C": "other"}
    ballots = [
        Ballot(voter="A", ranking=["B", "C"]),
        Ballot(voter="B", ranking=["A", "C"]),
    ]
    tally = _tally(
        ballots,
        member_weights={"A": 1.0, "B": 1.0, "C": 0.0},
        final_answers=finals,
    )
    assert tally.winner == "A"
    assert tally.tie_broken is False
