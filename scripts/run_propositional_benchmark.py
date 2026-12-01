"""Run the public deterministic propositional proof-kernel evaluation suite."""
from __future__ import annotations

import argparse
import itertools
import json
from pathlib import Path
from typing import Any

from model_council.engine.mathematical_logic import (
    LogicFormula,
    evaluate_formula,
    formula_symbols,
)
from model_council.engine.resolution_proofs import prove_formula_entailment


def parse_formula(raw: dict[str, Any]) -> LogicFormula:
    op = raw.get("op")
    if op == "atom":
        return LogicFormula(operator="atom", symbol=raw.get("symbol"))
    return LogicFormula(
        operator=op,
        operands=tuple(parse_formula(item) for item in raw.get("args", [])),
    )


def oracle(premises: tuple[LogicFormula, ...], conclusion: LogicFormula):
    names = tuple(sorted({
        name for formula in (*premises, conclusion)
        for name in formula_symbols(formula)
    }))
    if len(names) > 12:
        raise ValueError("Independent oracle is limited to 12 variables.")
    for values in itertools.product((False, True), repeat=len(names)):
        assignment = dict(zip(names, values, strict=True))
        if all(evaluate_formula(p, assignment) for p in premises):
            if not evaluate_formula(conclusion, assignment):
                return False, assignment
    return True, None


def run_suite(path: Path) -> dict[str, Any]:
    suite = json.loads(path.read_text(encoding="utf-8"))
    if suite.get("schema_version") != 1:
        raise ValueError("Unsupported benchmark schema.")
    results = []
    for task in suite["tasks"]:
        premises = tuple(parse_formula(p) for p in task["premises"])
        conclusion = parse_formula(task["conclusion"])
        valid, oracle_model = oracle(premises, conclusion)
        expected = "entailed" if valid else "counterexample"
        if task["expected"] != expected:
            raise ValueError(f"Incorrect benchmark label: {task['id']}")
        result = prove_formula_entailment(premises, conclusion)
        proof_ok = (
            result.status == "entailed_verified"
            and result.certificate is not None
            and result.verification is not None
            and result.verification.valid
        )
        model_ok = (
            result.status == "counterexample_found"
            and result.countermodel is not None
            and all(evaluate_formula(p, result.countermodel) for p in premises)
            and not evaluate_formula(conclusion, result.countermodel)
        )
        correct = proof_ok if valid else model_ok
        results.append({
            "task_id": task["id"], "expected": expected,
            "solver_status": result.status, "correct": correct,
            "proof_steps": len(result.certificate.steps) if result.certificate else 0,
            "oracle_countermodel": oracle_model,
        })
    passed = sum(item["correct"] for item in results)
    entailed = [r for r in results if r["expected"] == "entailed"]
    counterexamples = [r for r in results if r["expected"] == "counterexample"]
    return {
        "suite_id": suite["suite_id"],
        "suite_kind": "public_regression_not_hidden_holdout",
        "total": len(results), "passed": passed,
        "accuracy": passed / len(results) if results else 0.0,
        "entailed_verified": sum(r["correct"] for r in entailed),
        "entailed_total": len(entailed),
        "counterexamples_checked": sum(r["correct"] for r in counterexamples),
        "counterexample_total": len(counterexamples),
        "results": results,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--suite", type=Path, default=Path("benchmarks/propositional-proof-v1.json")
    )
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    report = run_suite(args.suite)
    rendered = json.dumps(report, indent=2, sort_keys=True)
    if args.output:
        args.output.write_text(rendered + "\n", encoding="utf-8")
    print(rendered)
    return 0 if report["passed"] == report["total"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
