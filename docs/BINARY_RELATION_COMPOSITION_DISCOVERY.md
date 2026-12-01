# Binary relation composition discovery

## Candidate grammar

This research extension enumerates candidates over the explicit binary
predicate vocabulary found in the supplied typed premises:

`forall x,y,z. R(x,y) and S(y,z) -> T(x,z)`

For `n` eligible binary relation symbols, the ordered candidate space is
`n^3`. A hard candidate limit is checked before proof search begins. Symbols
used at mixed or non-binary arities are excluded and reported.

## Evidence contract

Each candidate is classified as:

- `proved`: a first-order resolution certificate was independently replayed.
- `refuted_by_finite_model`: a finite interpretation satisfies all supplied
  premises and falsifies the candidate, and the independent model checker
  accepted that interpretation.
- `unknown`: neither evidence type was established within configured limits.

The report includes a digest of the exact premise sequence, a digest for each
candidate, and a digest for the proof or countermodel certificate when present.
The theorem is relative to the supplied premises; it is not an unconditional
mathematical truth.

## Limits and research status

This is a bounded relation-composition enumerator, not unrestricted theorem
discovery. It does not parse prose, infer missing definitions, establish
novelty, or conclude truth from failure to find a finite countermodel. A finite
countermodel refutes a candidate; bounded failure to find one remains unknown.

The test corpus is generated and local to this feature. It is not an
independent held-out benchmark, and passing CI does not establish broad
discovery performance. Keep this feature experimental until externally
curated held-out tasks measure proof coverage, countermodel coverage, unknown
rates, and resource consumption.
