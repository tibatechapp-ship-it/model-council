# DPLL Propositional Search Engine

## What executes

This module implements deterministic DPLL search over propositional CNF:

1. Scan clauses under the current partial assignment.
2. Detect a satisfied clause, a unit clause, or a conflict.
3. Apply unit propagation to a fixed point.
4. If unresolved clauses remain, choose a variable from the shortest unresolved
   clause, with lexical tie-breaking.
5. Explore false then true branches, recording decisions and backtracks.
6. Validate every returned satisfying assignment against every original clause.

The search is bounded by a caller-configurable node limit (maximum 1,000,000).
If the limit is reached, the engine returns `unknown`, never `unsat`.

## Result meanings

- `sat`: a concrete Boolean assignment was checked against all input clauses.
- `unsat`: the DPLL decision tree was exhausted within the configured limit.
- `unknown`: the search-node limit was reached before a result.

The trace records unit propagations, decisions, conflicts, backtracks, and
solutions. The trace is diagnostic evidence of this implementation's search;
it is not yet a proof certificate checked by a separate verifier.

## Deliberate boundaries

- Classical propositional CNF only; no quantifiers or arithmetic theories.
- No natural-language-to-CNF translation is claimed.
- No CDCL learning, watched literals, clause minimization, or parallel search yet.
- No claim of state-of-the-art SAT performance.
- No UNSAT proof certification yet; an independently checkable resolution
  certificate is a required next milestone.

## Why this is a computational core

Unlike strategy labels or planning records, `solve_cnf` performs actual
search: propagation, branching, conflict detection, backtracking, bounded
termination, and model validation. It is the first executable search kernel
that later mathematical reasoning layers can call.
