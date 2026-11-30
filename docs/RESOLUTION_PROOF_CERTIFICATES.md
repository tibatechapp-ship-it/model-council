# Resolution Proof Certificates

## Goal

The DPLL search engine can exhaust a bounded decision tree and report UNSAT.
This module adds a different kind of evidence: a resolution refutation whose
individual inference steps can be replayed by a separate verifier.

## Generation

`build_resolution_refutation(problem, max_resolution_steps=...)` performs
bounded propositional resolution saturation:

1. Treat each input clause as a premise with a stable identifier.
2. Select pairs of known clauses.
3. Resolve complementary occurrences of a selected pivot variable.
4. Discard tautological resolvents and clauses already known.
5. Continue until the empty clause is derived or the step budget is reached.

The result is one of:

- `refutation_found`: a certificate ending in the empty clause.
- `no_refutation_found`: the finite resolution closure was exhausted without
  deriving the empty clause.
- `unknown`: the configured derivation budget was reached.

This is a deliberately bounded reference implementation, not a high-performance
SAT/SMT solver. Resolution closure can grow exponentially.

## Independent verification

`verify_resolution_refutation(problem, certificate)` does not call the
generator or DPLL. It:

- Recomputes a SHA-256 digest of the exact declared variables and input clauses.
- Reconstructs the original premise clauses.
- Checks that each proof step cites two earlier clauses.
- Recomputes the resolvent from the stated pivot.
- Rejects invalid pivots, missing parents, altered resolvents, and duplicate IDs.
- Requires the declared final step to be the empty clause.

A valid certificate therefore establishes propositional CNF unsatisfiability
provided the supplied CNF accurately represents the intended problem.

## Assurance boundary

The certificate checker validates the resolution derivation, not the
natural-language-to-formula translation or the Tseitin encoder that produced
the CNF. Those remain separate trusted boundaries. The generator's output is
not considered verified until the independent verifier accepts it.

## End-to-end formula API

`prove_formula_entailment(premises, conclusion)` connects the layers:

1. DPLL checks the encoded premises plus the negated conclusion.
2. If SAT, it returns a countermodel checked against the original formula trees.
3. If UNSAT, bounded resolution saturation constructs a refutation.
4. The independent verifier replays the certificate.
5. Only an accepted certificate yields `entailed_verified`.

If either search budget is exhausted, the result is `unknown`. A DPLL UNSAT result alone is not promoted to a verified proof.
