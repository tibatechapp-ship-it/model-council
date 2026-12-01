# Counterexample-first unary conjecture laboratory

## Capability

`discover_unary_implications` takes typed first-order premises, extracts the
unary predicate vocabulary, and deterministically enumerates every ordered
candidate of the form:

```
forall x. P(x) -> Q(x)
```

Each candidate is checked against the supplied premises by the existing
first-order entailment engine. It is classified as:

- `proved`: an independently replayed resolution proof exists.
- `refuted_by_finite_model`: a finite structure satisfies every premise and
  falsifies the candidate, and the independent model checker accepts it.
- `unknown`: neither result was established within the configured bounds.

The report binds the premise and conjecture digests to proof/model certificate
digests, and records skipped predicate signatures and resource outcomes.

## Scope and limits

This is a bounded conjecture enumerator for unary implications, not a general
mathematical discovery system. It does not parse natural language, invent new
predicate vocabularies, synthesize definitions, prove novelty, or infer that
absence of a finite countermodel means truth. Its candidates are generated
from an explicit typed vocabulary supplied by the caller.

A verified countermodel is a valid refutation. A bounded search failure is
always `unknown`. A proved candidate is only a theorem relative to the exact
supplied premises, not an unconditional theorem of mathematics.

## Next research boundary

Extend candidate grammars only with a declared signature and benchmark corpus.
Add independent held-out tasks before claiming discovery coverage. Candidate
novelty requires comparison with external mathematical literature and cannot
be inferred from the local catalogue alone.
