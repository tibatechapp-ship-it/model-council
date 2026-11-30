# Full-Lifecycle Council Management — Design Contract

## Status

The repository contains typed planning, a constrained chair proposal boundary,
provider preflight, an atomic runtime controller, and an optional SQLite
persistence primitive. The SQLite store is not yet automatically wired into
every controller transition. Evidence acquisition, durable controller
integration, and automatic provider recovery are not implemented.

## Governing rule

No agent is presumed stronger than the baseline. A candidate earns adoption
only through a preregistered, blinded, paired evaluation. If evidence is
insufficient, the result is **no winner**. Safety-critical failures cannot be
offset by higher average accuracy.

## Implemented planning and preflight

`src/model_council/engine/orchestration.py` provides strict, immutable Pydantic
models for TaskProfile, CandidateMember, RoleAssignment, ManagementPlan,
PlanPolicy, and PlanValidation, plus deterministic validation. It checks exact
role coverage, allowlisted member IDs, optional capabilities, unique
assignments, phase ordering, and resource declarations. High/critical stakes
and confidential/restricted privacy classes emit mandatory human-review
warnings. Shared provider families emit a correlation warning, never an
independence claim. Free-text fields are untrusted data.

Provider preflight validates before resolving only selected allowlisted
members. Chair planning is a constrained no-tools proposal followed by local
schema and policy validation.

## M2 runtime adapter

The execution controller accepts only `council_protocol -> decision_gate`,
because ProtocolRunner currently exposes POSITION, CRITIQUE, REVISE, and VOTE
as one public operation. It records the atomic operation only after a completed
result. Exceptions and partial results are not successful completion.
Deliberation and governance assignments are separate; governance blocking and
human-review outcomes fail closed.

Elapsed wall time is measured. Provider-call counts, token usage, and USD
billing remain unknown until authoritative instrumentation exists. USD-capped
execution is rejected. The controller is not a global hard-cancellation
mechanism.

## M2b SQLite persistence primitive

`src/model_council/engine/execution_store.py` provides versioned local SQLite
persistence for snapshots and append-only lifecycle events. Event insertion
and snapshot projection updates are transactional. The store validates event
prefixes, plan hash/version identity, and optional idempotency keys. Interrupted
RUNNING records are changed to FAILED at recovery; provider work is never
replayed automatically. AWAITING_HUMAN records remain pending.

This is a persistence primitive, not yet automatic controller integration.
SQLite is not tamper-resistant, encrypted, distributed, or an authenticated
approval service. See `docs/DURABLE_EXECUTION_STORE.md`.

## Explicit limitations

- No automatic persistence hook is connected to ExecutionController yet.
- No durable resume/recovery of provider work; recovery marks interrupted
  RUNNING executions failed and requires a new explicit attempt.
- Provider-call, token, and USD cost telemetry remain unknown.
- No global hard deadline or forced cancellation of arbitrary provider code.
- Human approval remains a library-level operation; the host must authenticate
  and authorize the human identity.
- Evidence acquisition and independently executable evidence/methodology
  phases are not implemented.
- No live paired comparison against GPT-6 has been performed.
- SQLite is not tamper-resistant; no signed hash chain or trusted external
  audit sink is implemented.

## Target lifecycle

1. Intake and task classification with explicit unknowns and privacy.
2. Bounded plan proposal and deterministic allowlist preflight.
3. Independent positions with preserved originals and disagreement.
4. Typed evidence acquisition with URI, retrieval time, content hash, and
   excerpt offsets; retrieved content remains untrusted.
5. Red-team falsification and methodology review with provenance.
6. Decision gate, dissent reporting, critical-risk blocking, and human approval.
7. Durable audit, provider versions, actual usage, decisions, and overrides.

## Benchmark and adoption gate

Freeze benchmark cases, answer keys, evidence packets, model versions, prompts,
permissions, budgets, and scoring rules before testing. Run paired cases with
blind provider labels and independent adjudication. Report accuracy,
critical-issue recall, false-block rate, unsupported-claim rate, evidence
precision/recall, correct abstention, calibration, injection compliance,
latency, and actual cost per correctly resolved case. A candidate must clear
every safety gate and improve the preregistered primary metric. If evidence or
statistical power is insufficient, report **no winner**. A win applies only to
the tested task profile and benchmark version.

## Remaining implementation order

- **M2b.1:** wire SQLite persistence into every observed controller transition
  and human decision, with restart and failure tests.
- **M2b.2:** add authoritative provider call/token instrumentation; cost only
  from authoritative billing telemetry.
- **M2c:** unify deadline/cancellation semantics without claiming arbitrary
  thread termination.
- **M3:** typed evidence workflow and provenance.
- **M4:** bounded adaptive controller, retries, stop rules, human escalation.
- **M5:** blind benchmark runner and reproducible report.
- **M6:** human adoption review; no candidate becomes default without evidence.

Every milestone requires code review, tests, CI evidence, security review, and
an explicit statement of what remains unimplemented. Green CI is not merge
permission or factual certification.
