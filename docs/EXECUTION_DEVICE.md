# Execution Device — M2 Runtime Boundary

## What is executable now

The runtime controller accepts only the explicit plan graph:

`council_protocol -> decision_gate`

The existing `ProtocolRunner` owns POSITION, CRITIQUE, REVISE, and VOTE as one
public operation. Until it exposes independently testable phase boundaries,
the controller treats that operation as atomic. It does not manufacture
completion events for evidence review, red-team review, methodology review, or
revision as separate management phases.

## Separate teams

- `ManagementPlan.assignments` selects deliberation seats.
- `ManagementPlan.governance_assignments` selects the five independent
  governance roles.
- A member ID cannot be reused across either team.
- Governance assignments must cover chair, red team, evidence auditor,
  methodology auditor, and security/cost auditor.
- The governance team is constructed separately and is never inserted into
  the deliberation member list.

## Execution and audit semantics

- Plan and capability policy validation happens before provider resolution.
- Only allowlisted selected providers are resolved.
- The controller measures elapsed wall time and records the observed atomic
  protocol result.
- Provider-call counts and token usage remain `None` (unknown), not zero:
  the provider boundary does not yet expose authoritative usage telemetry.
  The ledger represents unobserved usage as `None`, never as zero.
  Consequently, provider-call and total-token plan limits are policy-validated
  but are not hard runtime-enforced until provider instrumentation exists.
- The controller rejects USD budget plans until authoritative billing telemetry
  is available; a configured cost ceiling is not treated as enforceable merely
  because a policy field exists.
- A non-completed protocol result or raised runtime exception is not recorded
  as successful completion.
- A governance `blocked` outcome blocks execution; `review_required`, a missing
  report for a required governance team, or a malformed status forces the
  human decision gate.
- High/critical stakes stop at the human decision gate. The returned
  `ExecutionOutcome` carries the in-memory ledger handle needed to record an
  explicit approval or denial. The current library call does not authenticate
  the human identity; a host/API integration must enforce identity and
  authorization before invoking the decision method.

## Explicit limitations

- The ledger remains in-memory; it is not durable, tamper-resistant, or
  recoverable after process loss.
- Elapsed wall-time overruns are detected after the atomic call and block its
  completion record. ProtocolRunner has its own deadline; governance review
  has a separate timeout, so this is not yet one global hard deadline.
- Custom providers that ignore timeouts may continue in background threads;
  arbitrary provider code cannot be forcibly cancelled.
- The controller cannot hard-cancel arbitrary provider code.
- No evidence-fetch, external action, or independent governance phase executor
  is exposed by this milestone.
- Provider calls, tokens, and USD cost are not claimed as measured.
- An execution completion means the council protocol returned a completed
  result; it does not certify the factual truth of the result or authorize
  external deployment.

## Next engineering gates

1. Add observable provider-call and response-usage instrumentation at the
   provider boundary, preserving unknown values where providers do not report.
2. Expose stable phase events from ProtocolRunner, then replace the atomic
   adapter only after failure/timeout/order tests pass.
3. Add durable SQLite-backed event persistence, transaction sequencing,
   schema versioning, and crash-recovery tests.
4. Add bounded evidence adapters and provenance validation as a separate
   capability, not as a simulated management phase.
