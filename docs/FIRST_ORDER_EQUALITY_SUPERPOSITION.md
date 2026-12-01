# First-Order Equality Resolution and Superposition

## Implemented inference rules

The bounded first-order proof search now supports two additional equality rules:

- **Equality resolution:** a negative equality literal (s \ne t) is removed when its two sides unify. The resulting substitution is applied to every remaining literal in the clause.
- **Superposition (raw paramodulation):** a positive equality literal (s=t) rewrites a selected subterm in another clause after unification. Every term position and both equality orientations are considered.

Equality is represented by the reserved predicate symbol `=` with exactly two arguments. Positive equality is interpreted as equality, not as an ordinary uninterpreted predicate.

## Independent checking

The certificate records the equality-literal index, target-literal index, orientation, target argument, exact term position, substitution, and resulting clause. Replay independently reconstructs target standardization-apart, checks the selected equality and subterm, checks substitution consistency, reconstructs the rewritten clause, and compares the complete result exactly.

Equality resolution is checked separately and requires the negative equality sides to become identical under the recorded substitution. These checkers do not call the inference generators.

## Deliberate limits

This is a **sound raw equality-inference extension**, not a complete ordered-superposition calculus. In particular:

- No simplification ordering, maximality constraints, literal selection, demodulation, or equality factoring is implemented.
- Search remains bounded by the existing clause, step, literal, and term-depth budgets.
- The search does not self-superpose a clause against a renamed copy of itself.
- No first-order model finder, arithmetic decision procedure, induction engine, or natural-language formalizer is provided.
- Failure to find a refutation remains `no_refutation_found` or `unknown`, never a countermodel or proof of non-entailment.

A verified certificate establishes only that the recorded inference sequence is valid under the implemented equality rules. It does not establish search completeness or correctness of an informal-to-formal translation.
