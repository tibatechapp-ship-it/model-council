"""Diagnostic for Popper's internal BANISH hook on a synthetic noiseless task.

This deliberately does NOT claim to test MODEL-COUNCIL candidate B-001:
there is no proven mapping from the frozen source candidate IDs to Popper's
internal Literal/frozenset program representation yet.

The experiment uses two fresh, identically configured generators:
one untouched baseline, and one generator where BANISH is injected while
its single solve iterator is suspended at the target model. The post-injection
enumeration continues on that SAME iterator; it never calls get_prog() twice
on one generator.
"""

import argparse
import json
import pathlib
import tempfile
import typing

SYNTHETIC_BIAS = """max_vars(3).
max_body(2).
head_pred(target,2).
body_pred(edge,2).
"""


def _new_generator(bias_path: pathlib.Path) -> tuple[typing.Any, typing.Any, typing.Any]:
    """Create the same noiseless non-recursive generator class Popper selects."""
    # Imports are local so importing this diagnostic does not make Popper a
    # mandatory dependency of MODEL-COUNCIL's ordinary test suite.
    from popper.loop import load_generator
    from popper.state import SearchState
    from popper.util import Settings

    settings = Settings(
        bias_file=str(bias_path),
        max_vars=3,
        max_body=2,
        max_vars_override=True,
        max_body_override=True,
        noisy=False,
        verbosity=0,
    )
    # get_bk_cons() normally populates this after Tester has inspected BK.
    # This isolated generator-level diagnostic has no BK or examples.
    settings.pointless = set()
    state = SearchState()
    generator = load_generator(settings, state, bkcons=[])
    return generator, state, settings


def _program_key(program: typing.Any) -> typing.Any:
    from popper.util import get_raw_prog

    return get_raw_prog(program)


def _program_text(program: typing.Any) -> str:
    from popper.util import format_prog

    return format_prog(program)


def run_experiment(target_index: int = 0) -> dict[str, typing.Any]:
    if target_index < 0:
        raise ValueError("target_index must be non-negative")

    with tempfile.TemporaryDirectory(prefix="popper-banish-") as temp_dir:
        bias_path = pathlib.Path(temp_dir) / "bias.pl"
        bias_path.write_text(SYNTHETIC_BIAS, encoding="utf-8")

        # Baseline is a complete, independent run with no injected constraint.
        baseline_generator, _, baseline_settings = _new_generator(bias_path)
        baseline_programs = list(baseline_generator.get_prog())
        baseline_keys = [_program_key(program) for program in baseline_programs]
        if not baseline_programs:
            raise RuntimeError("Baseline generated no candidate programs")
        if target_index >= len(baseline_programs):
            raise IndexError(
                f"target_index {target_index} outside baseline size "
                f"{len(baseline_programs)}"
            )

        target_program = baseline_programs[target_index]
        target_key = _program_key(target_program)

        # A second fresh run: inject while get_prog() is suspended on the
        # target yield, then continue consuming that same iterator.
        injected_generator, _, injected_settings = _new_generator(bias_path)
        from popper.util import BANISH

        after_keys = []
        target_seen = False
        injected = False
        for program in injected_generator.get_prog():
            key = _program_key(program)
            if key == target_key:
                target_seen = True
                injected_generator.constrain([(BANISH, program)])
                injected = True
                continue
            after_keys.append(key)

        if not target_seen or not injected:
            raise RuntimeError(
                "Target was not encountered in the injected run; "
                "the baseline and injection runs are not comparable"
            )

        baseline_set = set(baseline_keys)
        after_set = set(after_keys)
        removed = baseline_set - after_set
        unexpected = after_set - baseline_set
        baseline_has_unique_keys = len(baseline_keys) == len(baseline_set)
        after_has_unique_keys = len(after_keys) == len(after_set)
        exact_single_removal = (
            removed == {target_key}
            and not unexpected
            and baseline_has_unique_keys
            and after_has_unique_keys
        )

        return {
            "schema_version": "1.0.0",
            "experiment": "popper_internal_banish_generator_diagnostic",
            "popper_mode": "noiseless",
            "generator_class": type(injected_generator).__name__,
            "generator_module": type(injected_generator).__module__,
            "recursion_enabled": injected_settings.recursion_enabled,
            "max_rules": injected_settings.max_rules,
            "single_solve": injected_settings.single_solve,
            "bk_constraints": "empty_by_design",
            "examples_loaded": False,
            "baseline_generator_count": len(baseline_programs),
            "baseline_unique_count": len(baseline_set),
            "baseline_keys_unique": baseline_has_unique_keys,
            "target_index": target_index,
            "target_program": _program_text(target_program),
            "target_seen_during_injection_run": target_seen,
            "banish_injected_while_solve_iterator_suspended": injected,
            "same_iterator_consumed_after_injection": True,
            "post_injection_unique_count": len(after_set),
            "post_injection_keys_unique": after_has_unique_keys,
            "removed_count": len(removed),
            "unexpected_count": len(unexpected),
            "exact_single_removal": exact_single_removal,
            "result": "pass" if exact_single_removal else "fail",
            "scope_limitations": [
                "Synthetic E/2-like task only; not MODEL-COUNCIL B-001.",
                "No Tester, examples.pl, or get_bk_cons() path is exercised.",
                "This tests generator-level BANISH behavior, not popper(settings) lifecycle equivalence.",
                "A pass does not establish a 56-candidate exact-blocking encoder.",
            ],
            "baseline_and_injected_settings": {
                "noisy": baseline_settings.noisy,
                "same_noisy_setting": baseline_settings.noisy == injected_settings.noisy,
                "max_vars": baseline_settings.max_vars,
                "max_body": baseline_settings.max_body,
            },
        }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--target-index",
        type=int,
        default=0,
        help="zero-based index of the baseline Popper program to banish",
    )
    parser.add_argument("--output", type=pathlib.Path)
    args = parser.parse_args()

    report = run_experiment(args.target_index)
    rendered = json.dumps(report, indent=2, sort_keys=True) + "\n"
    if args.output:
        args.output.write_text(rendered, encoding="utf-8")
    print(rendered, end="")
    return 0 if report["exact_single_removal"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
