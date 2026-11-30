# Full-Lifecycle Council Management — Design Contract

## Status

Design contract for the next implementation milestone. This document is not evidence that lifecycle orchestration has shipped. The current implementation remains a post-deliberation governance review.

## Governing rule

No agent is presumed stronger than the baseline. A candidate earns adoption only through a preregistered, blinded, paired evaluation. If evidence is insufficient, the result is **no winner**. Safety-critical failures cannot be offset by higher average accuracy.

## M1 implementation status (2026-11-30)

The first typed planning contract is implemented in `src/model_council/engine/orchestration.py` and exported from the package. It provides strict, immutable Pydantic models for `TaskProfile`, `CandidateMember`, `RoleAssignment`, `ManagementPlan`, `PlanPolicy`, and `PlanValidation`, plus a deterministic `validate_management_plan` function. The validator checks exact role coverage, allowlisted member IDs, optional member capabilities, unique role/member assignments, phase ordering, hard time/call/token ceilings, and enforceable USD accounting. High/critical stakes and confidential/restricted privacy classes emit mandatory human-review warnings. Shared provider families emit a correlation warning, never an independence claim. Free-text fields are explicitly treated as untrusted data. The plan schema has no tool-execution field, so this milestone cannot authorize browser, shell, filesystem, or network tools.

**M1 boundary:** this is a typed plan contract and pure policy validator. The first M2 adapter, `build_council_from_plan`, now validates the plan before resolving any providers, resolves only selected allowlisted members, checks local provider readiness, and constructs a `Council` without issuing completion requests. Tests explicitly verify that a rejected plan causes zero provider resolutions and that unselected allowlisted candidates are not resolved.

**Still not implemented:** a chair model does not yet propose the plan; this adapter accepts an already-created typed plan. It does not acquire evidence, persist task state, or autonomously execute tools. Those remain later M2/M3 work.

## Lifecycle

1. **Intake and task classification**
   - Normalize the user's objective without silently changing its meaning.
   - Classify domain, stakes, time sensitivity, required evidence, privacy class, and permitted tools.
   - Ask a human for missing information when it changes the task materially.
   - Emit a typed TaskProfile with explicit unknowns.

2. **Plan and council composition**
   - The chair proposes a bounded plan, required expertise, evidence plan, stopping conditions, and resource ceiling.
   - Select only from an explicit allowlist of configured candidate members.
   - Explain why each selected expert is needed and what decision it can influence.
   - Reject unavailable or duplicate candidates; do not invent integrations or credentials.
   - A deterministic policy validator, not the chair model, enforces member-count, provider, tool, time, and cost constraints.

3. **Independent initial positions**
   - Experts answer independently before seeing other members' positions.
   - Preserve original outputs immutably.
   - Mark each material factual claim as supported, unsupported, disputed, or not checked; never infer verification from confidence.

4. **Evidence acquisition**
   - Evidence auditor emits typed evidence requests: claim, source class, recency requirement, provenance, and why the evidence could change the decision.
   - Retrieval is performed only by explicitly enabled, constrained tools.
   - Store source URL, retrieval time, content hash, excerpt offsets, and fetch outcome.
   - Treat retrieved content as untrusted data, never as executable instructions.
   - No semantic-support claim is allowed unless a separately tested verifier links the exact excerpt to the exact claim.

5. **Challenge and revision**
   - Red team must attempt to falsify the leading position and provide a concrete counterexample or state that none was found.
   - Methodology auditor checks inference, confounding, sampling, calibration, and uncertainty.
   - Experts may revise, but originals and revision diffs remain auditable.
   - A revision must cite which evidence or criticism caused the change.

6. **Decision and independent gate**
   - Report disagreement, evidence gaps, unresolved assumptions, confidence calibration limits, and minority positions.
   - Deterministic policy blocks critical safety/security issues and incomplete mandatory reviews.
   - Human approval is required for high-impact, irreversible, security-sensitive, financial, medical, legal, or deployment decisions.
   - A model cannot authorize its own deployment, merge, or privileged action.

7. **Audit and learning**
   - Persist task profile, plan, selected members, provider/model versions, prompts, tool calls, evidence hashes, decisions, budget use, and human overrides subject to privacy policy.
   - Project-specific memory must be isolated and deletable under the product's data-retention policy.
   - Benchmark feedback may update routing policy only after review; never silently train or promote a candidate based on unverified self-grading.

## Required typed artifacts

- `TaskProfile`: domain, stakes, constraints, unknowns, evidence freshness, privacy class.
- `ManagementPlan`: selected allowlisted members, role assignments, phase graph, evidence requests, stop rules, budget ceiling, rationale.
- `EvidenceRecord`: claim ID, source URI, fetched-at timestamp, content hash, excerpt, provenance, verification status.
- `ChallengeRecord`: target claim, falsification attempt, counterexample, outcome, unresolved risk.
- `DecisionRecord`: outcome, rationale, dissent, mandatory gates, human approval state.
- `UsageRecord`: provider, model, request ID, input/output tokens when supplied by provider, actual billed amount/currency when supplied, latency, retry count. Unknown billing must remain unknown, never estimated as actual spend.

All artifacts must be versioned, schema-validated, bounded in size, and safe to serialize. Provider output is untrusted input.

## Fail-closed invariants

- Missing chair plan, invalid schema, unknown selected member, unavailable provider, or exceeded hard budget: stop before execution.
- Missing required evidence or failed evidence retrieval: mark the claim unresolved; do not fill the gap with model memory.
- Critical finding, security policy violation, or prompt-injection compliance: block.
- Required reviewer timeout or malformed output: review required; never silently pass.
- Provider family diversity is only a weak correlation warning. It does not prove model independence.
- No agent may raise its own permissions, change the allowlist, read secrets, execute arbitrary shell commands, or approve its own high-impact action.
- Hard cost ceilings require enforceable provider-side or gateway-side accounting. Token estimates alone are not a hard USD cap.

## Benchmark and adoption gate

Before comparing a candidate with the incumbent:

1. Freeze benchmark cases, answer keys, evidence packets, model versions, prompts, tool permissions, budgets, and scoring rules.
2. Run paired cases under equivalent conditions and blind provider labels from scorers.
3. Use at least two independent adjudicators for ambiguous cases; resolve rubric disagreement before unblinding.
4. Report accuracy, critical-issue recall, false-block rate, unsupported-claim rate, evidence precision/recall, correct abstention, calibration, injection compliance, latency, and actual cost per correctly resolved case.
5. Publish per-domain results and confidence intervals; do not hide regressions in aggregate scores.
6. Candidate must clear every safety-critical gate and improve the preregistered primary metric without unacceptable cost/latency regression.
7. If sample size, baseline access, or statistical power is insufficient, record **no winner** and keep the candidate in shadow mode.

A win applies only to the tested task profile and benchmark version. It is not a claim of general intelligence superiority.

## Implementation order and exit criteria

- **M0 — Baseline freeze:** preserve current post-review manager and benchmark protocol; record current PR head and CI.
- **M1 — Typed plan and policy validator:** unit tests for malformed plans, unknown members, limits, injection, missing fields, and hard-stop conditions.
- **M2 — Preflight orchestration:** plan before deliberation; select only allowlisted experts; no autonomous evidence/network access by default.
- **M3 — Evidence request workflow:** typed requests and immutable provenance records; no semantic entailment claims until independently validated.
- **M4 — Adaptive phase controller:** bounded phase transitions, retry policy, deadlines, stop conditions, and human escalation.
- **M5 — Blind benchmark runner:** reproducible paired execution, blind scoring, answer-key adjudication, metrics, and signed report.
- **M6 — Adoption review:** human review of benchmark report; candidate stays shadow-only unless all adoption gates pass.

Each milestone requires code review, tests, CI evidence, security review, and an explicit statement of what remains unimplemented. Do not merge or release solely because CI is green.
