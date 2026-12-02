"""
BANISH suffix comparison and direct gen_rec constraint-builder tests.

The mock tests validate only the comparison harness. The Popper tests below
exercise the pinned generator's constraint builder at method level; they do
not run Clingo's solver or establish end-to-end BANISH enumeration behavior.
"""
from collections import Counter
from types import SimpleNamespace

import pytest


def run(gen_factory, target, constraint_factory=None):
    """Run a fresh generator, stop at target, optionally constrain, then drain."""
    gen = gen_factory()
    programs = iter(gen.get_prog())
    prefix = []
    while True:
        prog = next(programs, None)
        if prog is None:
            raise AssertionError("target never produced before generator ended")
        prefix.append(prog)
        if prog == target:
            break
    if constraint_factory is not None:
        gen.constrain(constraint_factory(target))
    return prefix, list(programs)


def check_banish_effect(gen_factory, target, banish_factory, oracle_excluded):
    oracle = Counter(oracle_excluded)
    prefix_a, suffix_a = run(gen_factory, target)
    prefix_b, suffix_b = run(gen_factory, target)
    prefix_c, suffix_c = run(gen_factory, target, banish_factory)

    assert prefix_a == prefix_b == prefix_c
    assert suffix_a == suffix_b

    removed = Counter(suffix_a) - Counter(suffix_c)
    added = Counter(suffix_c) - Counter(suffix_a)
    assert not added, f"BANISH introduced programs: {added}"
    assert removed == oracle, f"removed {removed} != oracle {oracle}"
    assert target not in suffix_c

    remaining = Counter(suffix_a) - oracle
    expected = []
    seen = Counter()
    for program in suffix_a:
        seen[program] += 1
        if seen[program] <= remaining[program]:
            expected.append(program)
    assert suffix_c == expected


class MockGen:
    """Mock only: bans the target and programs extending its prefix."""

    def __init__(self, programs):
        self.programs = list(programs)
        self.banned_prefixes = []

    def get_prog(self):
        for program in self.programs:
            if not any(program.startswith(prefix) for prefix in self.banned_prefixes):
                yield program

    def constrain(self, banned_program):
        self.banned_prefixes.append(banned_program)


PROGS = ["P01", "P02", "P03", "P04", "P04a", "P04b", "P05", "P06"]


def mock_factory():
    return MockGen(PROGS)


def test_mock_banish_removes_exactly_oracle():
    oracle = [p for p in PROGS if p.startswith("P04") and p != "P04"]
    check_banish_effect(mock_factory, "P04", lambda target: target, oracle)


def test_mock_detects_collateral_pruning():
    class Greedy(MockGen):
        def constrain(self, banned_program):
            self.banned_prefixes += [banned_program, "P05"]

    with pytest.raises(AssertionError):
        check_banish_effect(
            lambda: Greedy(PROGS), "P04", lambda target: target, ["P04a", "P04b"]
        )


def test_mock_detects_under_pruning():
    class Lazy(MockGen):
        def constrain(self, banned_program):
            pass

    with pytest.raises(AssertionError):
        check_banish_effect(
            lambda: Lazy(PROGS), "P04", lambda target: target, ["P04a", "P04b"]
        )


def _sample_program():
    from popper.util import Literal

    head = Literal("target", (0, 1))
    base = (head, frozenset({Literal("edge", (0, 1))}))
    recursive = (
        head,
        frozenset({Literal("target", (0, 2)), Literal("edge", (2, 1))}),
    )
    return base, recursive


def _bare_gen_rec():
    from popper.gen_rec import Generator
    from popper.util import Literal

    generator = Generator.__new__(Generator)
    generator.settings = SimpleNamespace(
        max_vars=3,
        max_rules=2,
        pi_enabled=False,
        head_literal=Literal("target", (0, 1)),
    )
    generator.seen_handles = set()
    generator.cached_handles = {}
    generator.new_seen_rules = set()
    return generator


def test_banish_gen_rec_unseen_handles_matches_hand_derived_constraint():
    """Exercise build_banish_constraint directly, without constructing Clingo."""
    generator = _bare_gen_rec()
    base, recursive = _sample_program()
    program = frozenset({base, recursive})

    actual = list(generator.build_banish_constraint(program))

    base_half = frozenset(
        {
            (True, "body_literal", (0, "edge", 2, (0, 1))),
            (True, "body_size", (0, 1)),
        }
    )
    recursive_half = frozenset(
        {
            (True, "body_literal", (1, "target", 2, (0, 2))),
            (True, "body_literal", (1, "edge", 2, (2, 1))),
            (True, "body_size", (1, 2)),
        }
    )
    assert actual == [base_half | recursive_half]


@pytest.mark.xfail(
    strict=True,
    reason=(
        "Pinned Popper v5.0.1 appends the seen recursive half to bases, "
        "leaving recs empty; confirm and fix upstream behavior before removing xfail."
    ),
)
def test_banish_gen_rec_seen_recursive_handle_matches_hand_derived_constraint():
    """Expected recursive seen-handle half is derived independently by hand."""
    generator = _bare_gen_rec()
    base, recursive = _sample_program()
    program = frozenset({base, recursive})

    recursive_handle = generator.make_rule_handle(recursive)
    generator.seen_handles.add(recursive_handle)

    actual = list(generator.build_banish_constraint(program))

    base_half = frozenset(
        {
            (True, "body_literal", (0, "edge", 2, (0, 1))),
            (True, "body_size", (0, 1)),
        }
    )
    recursive_seen_half = frozenset(
        {
            (True, "seen_rule", (recursive_handle, 1)),
            (True, "body_size", (1, 2)),
        }
    )
    assert actual == [base_half | recursive_seen_half]


def test_recursive_bias_selects_pinned_gen_rec(tmp_path):
    """The real recursive bias must select Popper's gen_rec implementation."""
    from popper.loop import load_generator
    from popper.state import SearchState
    from popper.util import Settings

    bias_path = tmp_path / "recursive-bias.pl"
    bias_path.write_text(
        "\n".join(
            (
                "enable_recursion.",
                "max_vars(3).",
                "max_body(2).",
                "head_pred(target,2).",
                "body_pred(edge,2).",
                "body_pred(target,2).",
            )
        )
        + "\n",
        encoding="utf-8",
    )
    settings = Settings(
        bias_file=str(bias_path),
        max_vars=3,
        max_body=2,
        max_vars_override=True,
        max_body_override=True,
        noisy=False,
        verbosity=0,
    )

    assert settings.recursion_enabled is True
    assert settings.max_rules == 2
    assert settings.single_solve is False

    generator = load_generator(settings, SearchState(), bkcons=[])
    assert type(generator).__module__ == "popper.gen_rec"
