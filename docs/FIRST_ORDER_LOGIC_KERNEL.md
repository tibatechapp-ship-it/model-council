# First-Order Logic Kernel

## Implemented scope

This branch adds an executable typed kernel for first-order syntax and a
single-inference resolution operation.

### Syntax

- Terms: variables and function applications (zero-arity functions represent constants).
- Predicate formulas with arbitrary bounded term arguments.
- Logical connectives: NOT, AND, OR, IMPLIES, IFF.
- Quantifiers: FORALL and EXISTS.
- Structural limits on term arity, formula node count, and formula depth.

### Substitution and unification

- Recursive term substitution.
- Occurs-check unification that rejects cyclic/infinite terms.
- Normalized substitutions.
- Free-variable calculation respecting quantifier scope.
- Capture-avoiding formula substitution with deterministic alpha-renaming.

### First-order resolution inference

Given two clauses, the kernel:
1. Standardizes variables in the right clause apart from variables in the left.
2. Finds complementary literals with the same predicate and arity.
3. Computes an MGU for their argument terms.
4. Applies the substitution to all remaining literals.
5. Returns the resolvent and the inference metadata.
6. Skips tautological resolvents.

## Explicit non-goals / limitations

This is not yet a complete first-order theorem prover. It does not currently
implement formula-to-CNF conversion, implication elimination, negation normal
form, prenex conversion, Skolemization, factoring, a fair saturation loop,
resolution proof certificates, or an independent first-order proof checker.
A single inference result is not a proof of a theorem.

Quantifier syntax is represented and substitution is capture-avoiding, but
there is no general quantifier semantics or model finder yet. No arithmetic,
induction, or natural-language formalization is provided.

The next engineering stage is a tested clausification pipeline with explicit
Skolem-function provenance, followed by factoring and fair bounded resolution
search with independently checkable derivation records.
