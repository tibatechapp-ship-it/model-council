# Propositional Logic Kernel

## Scope

This change adds an executable, bounded semantic kernel for classical
propositional logic. It is the first formal-logic layer; it is not a
natural-language parser, first-order logic engine, theorem prover, or
formal proof checker.

## Supported syntax

- Atomic propositions
- Negation
- Conjunction and disjunction
- Material implication
- Biconditional

Formula trees are immutable and validated for operator arity, maximum node
count, and maximum depth.

## Executable semantics

- Evaluate a formula under a complete Boolean valuation.
- Generate a complete truth table and classify a formula as a tautology,
  contradiction, or contingent formula.
- Check whether premises semantically entail a conclusion by exhaustive
  valuation enumeration.
- Return a concrete countermodel when entailment fails.

The default hard limit is 12 distinct propositional variables (4,096
valuations). Callers may lower the limit, but cannot raise it above 12.
Missing assignments, non-Boolean values, malformed formula trees, and
over-limit requests fail closed.

## Assurance boundary

A successful entailment result is exhaustive for the finite propositional
language represented by the supplied formula trees. It does not establish
that a natural-language statement was formalized correctly, nor does it
extend to quantified statements, infinite domains, arithmetic theories, or
informal mathematical proof. Those require separate parsers, logics, and
verification mechanisms.

## Next stages

1. Add a typed first-order formula language with explicit variable binding,
   quantifier scope, and finite-structure semantics.
2. Add safe parsing from a deliberately restricted notation into the typed
   syntax tree; preserve source spans and ambiguity rather than guessing.
3. Add natural-deduction proof objects and independently checkable inference
   rules.
4. Connect proof obligations to model-backed specialists and later a pinned
   Lean 4 checker adapter.
5. Evaluate formalization accuracy, proof validity, countermodel quality,
   and abstention separately on sealed, independently authored tasks.
