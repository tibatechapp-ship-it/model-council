# Propositional Proof Evaluation v1

Run from the repository root:

```bash
python scripts/run_propositional_benchmark.py
```

Each task label is checked against exhaustive truth-table semantics before the
solver is scored. Entailments count only when the generated resolution
certificate is independently replayed and accepted. Invalid entailments count
only when the returned countermodel satisfies every original premise and
falsifies the original conclusion.

This is a **public regression/evaluation suite, not a hidden holdout**. It
measures a bounded propositional proof kernel only. It does not measure
natural-language reasoning, first-order logic, mathematical discovery,
creative research, or any benefit from project memory. It establishes no
superiority over another solver.

A genuine memory ablation requires a separate hidden task set, fixed model and
tool budgets, a no-memory baseline, an identical memory-enabled arm, and
independent evaluation. Keep that holdout outside the development repository
and do not tune against it.
