# First-Order Resolution Search and Certificates

## Implemented scope

`build_first_order_resolution_refutation` performs deterministic binary
first-order resolution over a supplied clause set. It emits parent references
and the full inference record for every derived clause. Search is bounded by:
- maximum generated resolution steps;
- maximum number of known clauses;
- maximum term depth;
- maximum literals per clause.

If a resource bound or term-depth pruning prevents exhaustive search, the
result is `unknown`. The engine never turns a budget cutoff into a negative
answer.

`verify_first_order_resolution_refutation` checks the digest of the exact
input clauses, then replays every step in order. Each step is passed to the
separate single-inference checker, which independently reconstructs
standardization-apart, validates the substitution and pivot, and reconstructs
the resolvent. The declared final clause must be empty.

`prove_first_order_entailment` constructs the refutation target from the
premises and negated conclusion, clausifies it, searches for a refutation, and
returns `entailed_verified` only after independent replay accepts the full
certificate.

## Critical interpretation

- `entailed_verified` means a valid resolution refutation of the
  Skolem-CNF of premises plus negated conclusion was independently replayed.
- `unknown` means a resource limit or bounded clausification prevented a
  complete attempt.
- `no_refutation_found` means this implementation exhausted its binary
  resolution search without finding an empty clause. It is **not** a
  countermodel, and it is not a proof that the conclusion is not entailed.

The current search includes first-order factoring, but does not implement
equality reasoning/superposition, an independent first-order model finder,
arithmetic, induction, or a complete natural-language formalization layer.
Even with factoring, resource-bounded search can return unknown; absence of a
refutation must never be reported as satisfiability or non-entailment.

## Regression coverage

The automated suite covers simple and multi-step refutations, certificate replay,
forged resolvents, digest mismatch, term-depth pruning, resource cutoffs, and
the rule that search exhaustion is not reported as a model.

## Verification boundary

The proof checker replays the exact certificate and checks every inference.
It does not trust the search engine's internal clause database. The SHA-256
input digest binds the certificate to the exact ordered clause input. The
certificate is evidence of a derivation, not evidence that an informal
natural-language statement was formalized correctly.
