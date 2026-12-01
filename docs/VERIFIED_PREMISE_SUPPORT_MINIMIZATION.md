# Verified premise-support minimization

## Purpose

A theorem proved from a large premise set may depend on only a small subset.
This module searches for a smaller sufficient support and records evidence for
each removal decision. It is intended to expose the actual conditions needed
for a result, not merely repeat the entire supplied context.

## Method

1. Require an independently replayed proof from the original premise set.
2. Visit premises in their original deterministic order.
3. Attempt to remove one premise at a time.
4. Remove it only when the reduced premise set still yields an independently
   replayed proof.
5. Retain it as certified necessary only when a finite countermodel for the
   reduced set is independently checked.
6. Mark the support's minimality unconfirmed if the budget is exhausted or a
   removal check produces neither accepted evidence type.

## Meaning of the result

- `sufficient_verified`: the retained subset has an independently replayed
  proof of the conclusion.
- `deletion_minimal_verified`: removing any one retained premise has a
  checked finite countermodel. The result is minimal under single-premise
  deletion, not necessarily globally minimum-cardinality.
- `minimality_unconfirmed`: the sufficient support is proven, but at least
  one removal could not be conclusively classified.
- `not_established`: the original premise set did not produce a verified
  proof, so no support claim is made.

The process is bounded by an explicit maximum number of entailment checks.
Every premise set, conclusion, support subset, proof, and removal countermodel
is tied to a SHA-256 digest. The module does not infer natural-language
conditions or claim mathematical novelty.
