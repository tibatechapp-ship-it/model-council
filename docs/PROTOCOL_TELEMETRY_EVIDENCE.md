# Protocol telemetry evidence sidecar

The council transcript can be exported as a deterministic JSON evidence
sidecar using `serialize_protocol_evidence(result)`, then checked with
`verify_protocol_evidence(document)`. The helpers are also exported from
`model_council.evaluation`.

The envelope contains:
- council ID, completion timestamp, result status and overall duration
- ordered transcript events, including their original content and event metadata
- a SHA-256 digest for each event's content
- a SHA-256 digest over the canonical JSON payload

Telemetry semantics are checked rather than inferred:
- `complete`: both input and output token counts are present
- `partial`: exactly one count is present
- `unavailable`: neither count is present
- counts remain absent when the provider did not report them; no zeros or
  tokenizer estimates are introduced

Example:

```python
from model_council.evaluation import (
    serialize_protocol_evidence,
    verify_protocol_evidence,
)

document = serialize_protocol_evidence(deliberation_result)
verification = verify_protocol_evidence(document)
assert verification["valid"]
```

The evaluation-run schema v2 and fail-closed handling for unavailable token,
cost, and retry measurements are defined separately in the prerequisite
measurement-contract change. This transcript sidecar does not replace that run
record or its budget-verification gate.

## Boundaries

This is an integrity-checked transcript sidecar, not a run record accepted by
the sealed benchmark schema or Oracle Gate. It does not authenticate the
provider, operator, or transcript author; prove the transcript is truthful;
prove system independence or blinding; verify sandbox isolation; or establish
provider billing. The SHA-256 digest detects modification relative to the
sealed digest, but an attacker able to replace both payload and digest can
re-seal it. For authenticity, operators still need an independently held
signature key and trusted evidence custody.

The document includes raw transcript content. Store and share it only under
the data-handling policy for the underlying task; the serializer does not
upload it or write it to disk.
