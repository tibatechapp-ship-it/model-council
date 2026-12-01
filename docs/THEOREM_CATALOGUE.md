# Provenance-bearing theorem catalogue

The theorem catalogue adds an immutable, versioned record around the
structure-first theorem matcher.

## Record contract

Each theorem version carries:

- a stable theorem identifier and immutable record identifier;
- an explicit version and statement;
- declared mathematical domains and required conditions;
- source kind, title, locator, source version, and SHA-256 snapshot digest;
- an optional link to the prior version of the same theorem;
- optional proof-check run metadata bound to the exact statement and source
  snapshot digests.

Supersession links must resolve to an existing record for the same theorem.
Duplicate record identifiers and cyclic version histories are rejected.
A changed statement or source snapshot invalidates a previously recorded
checker binding.

## Retrieval semantics

retrieve_theorems compares only the frame's declared domain, givens,
assumptions, and structural features. Missing conditions remain missing;
domain mismatches remain explicit. A candidate match is a retrieval hint,
not a theorem application or proof.

## Proof assurance boundary

A recorded checker result is metadata, not a self-authenticating attestation.
Even when a run says accepted, the catalogue reports
checker_reported_acceptance_unverified. A separate verifier must fetch the
artifact, validate its digest, run the named checker in a controlled
environment, and bind the result to the exact statement/source version
before the system may claim machine-checked proof.

This module does not fetch sources, execute Lean, validate external URLs,
or promote theorem records automatically. No proof, completeness, or
cross-domain transfer claim follows from catalogue retrieval.
