# Bounded Finite First-Order Model Search

## Why this exists

A missing refutation is not a counterexample. The proof engine must not infer
non-entailment merely because bounded resolution failed. This module adds a
separate, bounded search for finite structures and an independent checker for
the resulting model certificate.

## Semantics

The input is a set of universally closed first-order clauses. The finite
structure has domain `{0, ..., n-1}` and a complete interpretation for every
function and predicate symbol appearing in the clauses.

- Constants are zero-arity function symbols.
- Function tables enumerate every input tuple in lexicographic order.
- Predicate truth tables use the same tuple order.
- Equality (`=`) is built-in identity on domain elements, not an uninterpreted
  predicate.
- Every assignment to the variables of every clause is checked.

The model certificate binds to the exact ordered input clauses with SHA-256.
The independent verifier checks signature completeness, table sizes, domain
values, the digest, and every clause under every assignment. It does not trust
the search routine's evaluation result.

## Entailment interpretation

When the bounded proof search does not produce a verified refutation, the
entailment path may search for a finite model of the Skolemized premises plus
the negated conclusion.

If the independent checker accepts that model, the result is
`not_entailed_verified`: the checked structure satisfies the refutation
target, and its reduct witnesses that the original premises do not entail
the conclusion.

## Hard limits and honest outcomes

- Domain size is bounded (default 2, maximum 5).
- The number of candidate interpretations is bounded (default 20,000).
- Clause-assignment checks are bounded (default 100,000).
- Function/predicate tables are limited to 10,000 cells per symbol.
- Signatures are limited to 32 function and 32 predicate symbols.
- `budget_exhausted` means the search could not finish within its budgets.
- `no_model_within_bounds` means all finite structures within the configured
  domain-size range were checked and none worked. It does **not** prove
  unsatisfiability: a larger finite or infinite model may exist.

This is a finite-model finder, not a general first-order decision procedure.
It does not prove that no model exists and does not replace the proof checker.
