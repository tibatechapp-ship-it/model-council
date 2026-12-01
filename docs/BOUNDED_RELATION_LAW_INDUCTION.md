# Bounded binary-relation law induction

## Purpose

The relation-law laboratory expands the conjecture space beyond implication
and composition templates. Given an explicit first-order signature, it
generates reflexivity, symmetry and transitivity candidates for each predicate
that occurs exclusively with arity two.

## Evidence rules

- `proved` requires a proof certificate accepted by the independent
  first-order replay verifier.
- `refuted_by_finite_model` requires a finite model satisfying every supplied
  premise and falsifying the candidate, accepted by the independent model
  verifier.
- `unknown` is retained whenever either evidence path is absent, rejected,
  or exceeds its configured resource bounds.

The report records the premise digest, candidate digest, proof or countermodel
digest, and search effort. Candidate generation is deterministic and bounded.

## Scope and limitations

This is bounded schema induction over an explicit typed vocabulary. It does
not parse natural language, invent predicate meanings, establish novelty, or
claim unrestricted discovery of mathematical laws. A proof establishes
entailment from the exact supplied premises, not empirical truth about an
external domain. A finite countermodel refutes the candidate in classical
first-order logic. Search exhaustion is never interpreted as a counterexample
or as proof.

The next research step is to synthesize candidate laws from minimized supports
across multiple independent premise sets, then evaluate them on a held-out
suite whose cases are not used during candidate generation.
