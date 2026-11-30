# Full-Lifecycle Council Management — Design Contract

## Status

The repository now contains typed planning, a constrained chair proposal boundary, provider preflight, and an in-memory execution ledger. It does **not** yet contain a controller that drives the existing deliberation protocol from a management plan, durable execution persistence, evidence acquisition, or automatic recovery. This document separates shipped behavior from the target lifecycle.

## Governing rule

No agent is presumed stronger than the baseline. A candidate earns adoption only through a preregistered, blinded, paired evaluation. If evidence is insufficient, the result is **no winner**. Safety-critical failures cannot be offset by higher average accuracy.

## Implemented planning and preflight

src/model_council/engine/orchestration.py provides strict, immutable Pydantic models for TaskProfile, CandidateMember, RoleAssignment, ManagementPlan, PlanPolicy, and PlanValidation, plus deterministic validate_management_plan. The validator checks exact role coverage, allowlisted member IDs, optional capabilities, unique role/member assignments, phase ordering, time/call/token ceilings, and enforceable USD accounting. High/critical stakes and confidential/restricted privacy classes emit mandatory human-review warnings. Shared provider families emit a correlation warning, never an independence claim. Free-text fields are untrusted data; the plan schema has no tool-execution field.

build_council_from_plan validates before resolving providers, resolves only selected allowlisted members, checks local provider readiness, and constructs a Council without issuing completion requests. Tests verify rejected plans cause zero provider resolutions and unselected candidates are not resolved.

propose_management_plan adds a constrained chair proposal boundary: it resolves only an allowlisted chair, refuses external disclosure for confidential/restricted tasks unless the provider is marked offline, sends one no-tools planning request, parses strict JSON, and validates the result locally. The provider timeout is a hint; a custom provider can ignore it, so it is not hard cancellation.

## Implemented execution ledger — limited groundwork

src/model_council/engine/execution.py provides an in-memory ExecutionLedger that revalidates the plan, records ordered lifecycle events, enforces declared call/token/time and configured USD ceilings when usage is supplied, and requires human approval at the decision gate for high/critical tasks.

**Important limitations:**
- The ledger is in-memory only; it is not durable, tamper-resistant, or recoverable after process loss.
- The ledger does not invoke providers, run protocol phases, or connect its phase events to ProtocolRunner.
- record_phase_completed records a caller assertion; it does not prove that the named work occurred.
- Usage is caller-supplied. Provider calls, tokens, and USD are not yet collected from authoritative provider/gateway billing telemetry.
- The existing ProtocolRunner runs its fixed POSITION → CRITIQUE → REVISE → VOTE sequence as one operation. Management-plan phases such as evidence review and methodology review do not map to implemented runner capabilities. No adapter may claim those phases are executed until the runtime exposes and tests them.
- No durable resume/recovery, retry idempotency, or hard cancellation of arbitrary provider code is implemented.

These limitations are deliberate boundaries, not completed features.

## Target lifecycle

1. **Intake and task classification:** normalize the objective, classify domain/stakes/freshness/privacy, preserve unknowns, and ask for materially necessary missing information.
2. **Plan and council composition:** chair proposes a bounded plan; deterministic policy selects only allowlisted members and enforces capabilities and budgets.
3. **Independent initial positions:** preserve original outputs and distinguish supported, unsupported, disputed, and unchecked claims.
4. **Evidence acquisition:** issue typed evidence requests and retain source URI, retrieval time, content hash, excerpt offsets, and fetch outcome. Retrieved content remains untrusted.
5. **Challenge and revision:** red team attempts falsification; methodology review checks inference and uncertainty; revisions retain provenance and diffs.
6. **Decision and independent gate:** report dissent and evidence gaps; block critical risks; require human approval for high-impact decisions.
7. **Audit and learning:** persist plans, events, provider/model versions, prompts, tool/evidence provenance, actual usage, decisions, and human overrides subject to privacy policy.

## Required typed artifacts

- TaskProfile: domain, stakes, constraints, unknowns, evidence freshness, privacy class.
- ManagementPlan: allowlisted assignments, phase graph, stop rules, resource ceilings, rationale.
- EvidenceRecord: claim ID, source URI, fetched-at timestamp, content hash, excerpt, provenance, verification status.
- ChallengeRecord: target claim, falsification attempt, counterexample, outcome, unresolved risk.
- DecisionRecord: outcome, rationale, dissent, mandatory gates, human approval state.
- UsageRecord: provider/model, request ID, input/output tokens when supplied, actual billed amount/currency when supplied, latency, retries. Unknown billing remains unknown; never estimate it as actual spend.

Artifacts must be versioned, schema-validated, bounded, and safe to serialize. Provider output is untrusted input.

## Fail-closed invariants

- Missing plan, invalid schema, unknown member, unavailable provider, or exceeded hard budget: stop before execution.
- Missing required evidence or failed retrieval: leave the claim unresolved.
- Critical finding, security violation, or prompt-injection compliance: block.
- Required reviewer timeout or malformed output: review required; never silently pass.
- Provider-family diversity is a weak correlation warning, not proof of independence.
- No agent may raise permissions, change the allowlist, read secrets, execute arbitrary shell commands, or approve its own high-impact action.
- Hard USD ceilings require enforceable provider-side or gateway-side accounting.

## Benchmark and adoption gate

Freeze benchmark cases, answer keys, evidence packets, model versions, prompts, permissions, budgets, and scoring rules before testing. Run paired cases with blind provider labels; use independent adjudicators for ambiguous cases; report accuracy, critical-issue recall, false-block rate, unsupported-claim rate, evidence precision/recall, correct abstention, calibration, injection compliance, latency, and actual cost per correctly resolved case. A candidate must clear every safety gate and improve the preregistered primary metric without unacceptable cost/latency regression. If evidence or statistical power is insufficient, report **no winner**. A win applies only to the tested task profile and benchmark version.

## Remaining implementation order

- **M2 — Runtime adapter:** expose actual protocol phase boundaries or explicitly model the current fixed protocol as one indivisible operation; connect events only to observed execution; collect truthful usage; add cancellation/failure tests.
- **M2b — Durable execution:** persist versioned events and snapshots with crash-safe recovery and idempotency; do not describe an in-memory ledger as an audit store.
- **M3 — Evidence workflow:** typed requests and immutable provenance; no semantic entailment claims until independently validated.
- **M4 — Adaptive controller:** bounded phase transitions, retry policy, deadlines, stop conditions, and human escalation.
- **M5 — Blind benchmark runner:** reproducible paired execution, blind scoring, adjudication, metrics, and signed report.
- **M6 — Adoption review:** human review of benchmark report; candidate stays shadow-only unless all gates pass.

Every milestone requires code review, tests, CI evidence, security review, and an explicit statement of what remains unimplemented. Green CI alone is not permission to merge or release.

## M2 runtime adapter — current implementation

The execution device now has a constrained runtime controller. It accepts only
`council_protocol -> decision_gate`, because the current ProtocolRunner exposes
the four deliberation phases as one public operation. The controller records
that operation only after it returns a completed result; runtime exceptions and
partial results are not marked as successful. Unsupported management-phase
graphs are rejected before provider resolution.

Deliberation assignments and governance assignments are now separate. The
governance team must contain all five distinct roles and cannot reuse a member
ID already assigned to deliberation. The governance reviewers are constructed
separately from the deliberation seats.

The controller records measured elapsed wall time. Provider-call count, token
usage, and USD billing remain unknown until the provider boundary exposes
authoritative telemetry. The ledger remains in-memory, and custom providers
may outlive a timeout in background threads. This is an M2 atomic adapter, not
the final durable execution service.
