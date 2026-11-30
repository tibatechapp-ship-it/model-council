# Evaluation run artifact schema v2: measurement availability

Schema v1 remains supported for existing records. It requires numeric token,
cost, and retry observations and cannot represent unknown values distinctly
from zero. New records should use `schema_version: 2`.

## Version 2 observation fields

- `usage_status`: `complete`, `partial`, or `unavailable`.
- `input_tokens` and `output_tokens`: non-negative integers or null. Complete
  requires both counts; partial requires exactly one; unavailable requires
  both null.
- `cost_status`: `measured` or `unavailable`. Unavailable requires
  `cost_usd: null`; it must not be represented as zero.
- `retry_status`: `tracked` or `unavailable`. Unavailable requires
  `retries: null`; it must not be represented as zero.
- `duration_seconds` remains a required numeric observation.

## Budget admission

Structural pair validation reports a per-system budget verification result.
A token budget is verified only when usage is complete; a cost budget only
when cost is measured; a retry budget only when retries are tracked. Duration
is checked directly. A known overrun is rejected. Any unavailable measurement
makes the overall budget result `not_evaluable`.

`validate_admitted_run_pair()` refuses Oracle admission when the budget result
is not `verified`. This refusal happens before reviewer nonces are consumed.
Therefore an artifact can be structurally valid without being eligible for
grading. Missing telemetry is not a pass.

## Current implementation boundary

The provider adapters can report native token usage and the council transcript
records it. The current runtime does not yet calculate monetary cost or track
individual HTTP retry attempts. Those fields must therefore remain null with
their explicit unavailable statuses in a v2 run record. This change does not
create run records automatically and does not claim a sandbox or benchmark
execution has occurred.
