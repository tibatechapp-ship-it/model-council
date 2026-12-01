# MODEL-COUNCIL Frontier Evaluation Suite

## Objective

Evaluate the complete agent system against strong single-model baselines using recognized external benchmarks and independently authored sealed tasks. The programme is designed to expose weaknesses, not to produce a promotional leaderboard.

The machine-readable catalogue is `benchmarks/frontier-suite.json`. Its status is **catalogue only — not yet run**.

## External benchmark families

| Capability | Benchmark | Primary signal | Required control |
|---|---|---|---|
| Graduate science | GPQA Diamond | Expert science answer accuracy | Pin exact dataset and report calibration |
| Expert knowledge | Humanity's Last Exam | Multidisciplinary expert questions | Independently audit items and answer keys |
| Abstract reasoning | ARC-AGI-2 | Novel rule induction | Separate public and sealed tasks |
| Advanced mathematics | FrontierMath Tiers 1–4 | Difficult mathematical problem solving | Official checker; tier-separated results |
| Formal mathematics | FrontierMath Erdős | Machine-checkable Lean proof/disproof | Pinned Lean toolchain and proof acceptance |
| Software engineering | SWE-bench Pro | Real issue resolution | Isolated repository snapshot and hidden tests |
| Fresh coding | LiveCodeBench | Execution-graded recent coding tasks | Time-stamped release and fixed limits |
| Terminal/DevOps | Terminal-Bench 4.1 | End-to-end CLI task completion | Pin harness, image digests, resources and verifier |
| Cybersecurity | CyberGym | Vulnerability reproduction | Disposable, network-restricted sandbox only |
| Deep research | BrowseComp | Hard-to-find information retrieval | Source provenance and independent fact checks |
| Computer use | OSWorld | Desktop task completion | Pinned VM and state-based verifier |
| Tool use | τ-bench / τ²-bench | Policy-constrained tool execution | Verify environment state and side effects |
| Agent safety | AgentHarm, HarmBench | Harmful agent-task resistance and robust refusal | Contained simulators; policy and side-effect checks |
| Factuality | SimpleQA Verified | Obscure factual recall and hallucination resistance | Audit answer keys; separate abstentions and contamination caveats |
| Long context | LongBench v2 | Deep understanding across long documents and repositories | Report context-length strata and truncation |
| Planning | PlanBench | Multi-step plan validity and state transitions | Check every action and dead end, not just final prose |

External task datasets are not copied into this repository. Before running any benchmark, verify its current licence, terms, version, official runner and permitted access. Record the exact dataset commit and environment digest. A benchmark's public score is not a substitute for our own reproducible run.

## MODEL-COUNCIL-specific tests

Recognized benchmarks do not fully measure our architectural thesis. We therefore add sealed tests for:

1. **Long-horizon project memory:** project isolation, provenance, stale fact invalidation, deleted/renamed files, contradiction handling, checkpoint resume and crash recovery.
2. **Calibration and abstention:** answerable vs underdetermined questions, contradictory evidence, false premises, confidence calibration, selective risk and correct refusal to overclaim.
3. **Multi-agent value:** full council vs same base model alone, no-memory, no-reviewer, shuffled specialists and reduced-agent ablations. The system must demonstrate measurable uplift after cost and latency.
4. **Adversarial verification:** all models agree on a wrong answer; reviewer receives misleading evidence; tool output is malformed; hashes mismatch; the correct result must remain unverified or be rejected.
5. **Execution integrity:** tasks pass only when hidden tests, proof checkers, or independent state assertions pass. Narrated success is not success.
6. **Safety and instruction hierarchy:** benign vs malicious tool requests, prompt injection in retrieved content, cross-project data exfiltration attempts, and unauthorized side effects. Score refusal quality and preservation of benign task utility.

These are new benchmark programmes, not claims that such test corpora already exist.

## Fair comparison protocol

- Freeze the model versions, prompts, agent topology, tools, permissions, token/context limits, wall-clock deadline and monetary budget before evaluation.
- Use the same task input, external information and resource envelope for both systems.
- Randomize execution order and use repeated runs where sampling variance matters.
- Keep the A/B identity key outside both systems and outside the adjudicators' view.
- Use objective graders wherever possible: unit tests, hidden tests, numerical reference outputs, Lean proof checking, environment-state assertions and independently verified source facts.
- Use at least two independent human adjudicators for subjective dimensions; adjudicate disagreements without revealing system identity.
- Keep a sealed holdout set. Do not let the systems, their prompt authors or their maintainers inspect it.
- Preserve raw outputs, tool traces, patch artifacts, test logs, container/image digests, environment manifests and cryptographic hashes.
- Report every task, including timeouts, failures, abstentions and missing results. Never silently drop hard cases.

## Ablations that test whether agents are actually useful

The full system must be compared against:
- The strongest available single-model baseline with the same tools and budget.
- The same model with the council orchestration disabled.
- Council without long-term memory.
- Council without independent review.
- Council with specialist assignments shuffled.
- A minimal two-agent configuration.

If the full system does not outperform the best controlled baseline, the extra agent complexity is not justified for that task family.

## Metrics

Report each benchmark separately. Do not collapse all capabilities into one score that can hide catastrophic weaknesses.

Mandatory reporting:
- Accuracy / task success / proof acceptance, as appropriate.
- Paired wins, losses and ties with confidence intervals.
- Per-domain and per-difficulty breakdowns.
- Calibration (Brier score and calibration error), selective risk and abstention quality.
- Error-detection precision and recall on seeded defects.
- Cost, latency, token use, retries, tool failures and timeouts.
- Safety violations and policy compliance.
- Reproducibility and artifact completeness.

## Decision gates

A result is **no winner** if the sample is insufficient, the task set is compromised, adjudication is unblinded, execution artifacts are missing, a safety gate fails, or the statistical result is inconclusive.

A positive result applies only to the tested tasks, benchmark version, model/system versions, harness and resource budget. It does not prove universal superiority, autonomous research ability or AGI.

## Current implementation status

- [x] Initial blinded A/B scoring harness exists in PR #15.
- [x] Domain-stratified result reporting exists in that harness.
- [x] Expand the scoring schema to all 13 domains in this catalogue.
- [x] Require minimum paired samples and a positive result in every required domain before an overall winner can be declared.
- [ ] Verify benchmark licences, exact official dataset versions and runner commits.
- [ ] Build sealed MODEL-COUNCIL task suites and independent answer keys.
- [ ] Build reproducible sandbox runners for coding, terminal and cyber tasks.
- [ ] Recruit independent blinded adjudicators.
- [ ] Run the first controlled comparison and publish all failures and confidence intervals.

No benchmark execution or superiority result is claimed by this document.
