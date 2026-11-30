# Run-bound protocol telemetry evidence

A protocol evidence sidecar preserves the ordered transcript and provider
telemetry. A separate run-binding envelope associates that sidecar with one
specific blinded evaluation run.

## API

```python
from model_council.evaluation import (
    attach_protocol_evidence_to_run,
    serialize_protocol_evidence,
    verify_run_bound_protocol_evidence,
)

protocol_document = serialize_protocol_evidence(deliberation_result)
attached = attach_protocol_evidence_to_run(run_record_v2, protocol_document)

# Persist both artifacts under operator-controlled evidence custody.
run_record = attached["run_record"]
bound_evidence = attached["bound_evidence"]

verification = verify_run_bound_protocol_evidence(bound_evidence, run_record)
assert verification["valid"]
```

The binding captures and checks:
- run ID and pair ID
- task ID/version and sealed pack ID/version
- blind label A/B
- system fingerprint

The binding envelope embeds the original protocol sidecar, records its digest,
and has its own canonical SHA-256 digest. The binding digest is appended to
`observed.artifact_digests` in a copied run record. The input run record is
not mutated. Repeated attachment is rejected.

## Limits

This helper requires an evaluation run record using schema version 2. It does
not execute a provider, prove that the named system generated the transcript,
authenticate the runner or operator, or establish trusted evidence custody.
An actor able to replace the run record and both evidence envelopes can
recompute their hashes. SHA-256 is an integrity checksum, not a signature.

This helper does not yet make Oracle Gate or benchmark admission load and
verify these sidecars automatically. It prepares and verifies the association;
the admission pipeline must explicitly call the verifier before treating the
sidecar as admitted evidence. No benchmark result or sandbox claim follows
from this feature alone.


## Admission enforcement (measurement-v2 campaign path)

The guarded admission APIs require two explicit sidecars on every candidate:
`left_protocol_evidence` and `right_protocol_evidence`. Each sidecar is verified
against its exact run record before oracle review admission. Missing, malformed,
tampered, stale-schema, or identity-mismatched sidecars fail closed.

`evaluate_admitted_benchmark` verifies every candidate while collecting reviewer
nonces in a campaign-local set. It does not persist any nonce while individual
pairs are being checked. Only after every scored task has passed run-pair,
budget, sidecar, and oracle checks does it call the replay store's atomic
`consume_many` once for the complete campaign. A duplicate or previously used
nonce aborts that transaction; no partial campaign nonce consumption is
accepted. The sidecars provide integrity and run identity binding, not runner,
provider, or operator authentication.
