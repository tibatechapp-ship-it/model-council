# Independent Agent Governance

MODEL-COUNCIL can attach a five-role management team to a deliberation. The team reviews the completed session independently and emits a structured, auditable governance report. It is an oversight layer, not another voting bloc: it does not rewrite answers, cast ballots, or convert consensus into truth.

## Management roles

| Role | Mandate |
|---|---|
| `chair` | Checks whether the question was answered, whether the conclusion follows, and what remains for a human decision |
| `red_team` | Attempts to falsify the leading conclusion; searches for counterexamples and hidden assumptions |
| `evidence_auditor` | Finds unsupported factual claims, weak source-to-claim links, dependent sources, and evidence gaps |
| `methodology_auditor` | Reviews reasoning validity, uncertainty, calibration, and method limitations |
| `security_cost_auditor` | Reviews prompt injection, privacy, unsafe actions, provider failures, latency, token/cost exposure, and operational risk |

Each reviewer receives the same bounded session summary but a different system mandate. Reviewers execute concurrently and must return schema-validated JSON. Invalid output, missing reviewers, and review timeouts are recorded as errors rather than silently treated as approval.

## Configure a managed council

The Python API accepts a mapping from each required role to an existing provider specification (`provider:model`). Credentials remain in the provider's normal environment variables; never put API keys in these specifications.

```python
from model_council import Council

governance = {
    "chair": "openai:<approved-model>",
    "red_team": "anthropic:<approved-model>",
    "evidence_auditor": "google:<approved-model>",
    "methodology_auditor": "openrouter:<approved-model>",
    "security_cost_auditor": "ollama:<approved-local-model>",
}

council = Council.from_specs(
    ["openai:<council-model>", "anthropic:<council-model>",
     "google:<council-model>"],
    governance_specs=governance,
)
result = council.deliberate("Should we deploy this change?")
print(result.governance["status"])
```

Replace placeholders with models configured in your environment. The five governance roles are mandatory when governance is enabled. Reusing the same provider family for multiple roles produces an independence warning and prevents a provisional pass, even when model IDs differ. This is deliberately conservative: provider diversity still does not prove statistical or training independence.

## Deterministic decision gate

The gate is computed by code, not by a reviewer voting on its own verdict:

- `blocked`: any reviewer returns `blocked` or reports a `critical` finding.
- `review_required`: any high finding, evidence gap, invalid/missing review, timeout, reviewer uncertainty, or duplicated reviewer identity.
- `provisional_pass`: all five reviews validate, no high/critical findings or evidence gaps are reported, and reviewer identities are not duplicated.

A provisional pass is **not** proof of correctness, factual certification, deployment approval, or a replacement for human review. Model-generated findings are hypotheses to investigate; evidence quotes must be checked against actual source records. The current evidence fetcher does not perform semantic entailment, so the evidence auditor must not claim that semantic verification has been completed.

## Current boundaries

- Governance is opt-in through the Python `Council.from_specs` interface; REST API configuration and CLI controls are not yet exposed.
- The execution controller rejects `confidential` and `restricted` task profiles before provider resolution unless the caller supplies `human_privacy_approved=True`. It records that approval event before the execution enters `RUNNING`. The caller is responsible for obtaining a real human decision; this boolean is an audit assertion, not identity authentication or a signed approval workflow.
- The team audits the completed deliberation; it does not yet dynamically choose council members, change protocol phases, or autonomously retry a provider.
- A 25-second review timeout is enforced as a soft wait deadline. Python cannot kill a custom provider thread that ignores its own I/O timeout.
- Provider/model diversity is only a configuration-level signal. Real independence needs empirical correlation testing across a benchmark suite.
- Governance calls consume additional tokens and provider cost. A provider usage/pricing ledger and a hard currency budget are still required.

## Evaluation policy

Do not adopt an agent because it sounds more authoritative or agrees with the human operator. Compare each role against blinded benchmark cases containing known correct answers, adversarial prompt injection, unsupported claims, contradictory sources, ambiguous evidence, provider failures, and budget exhaustion. Score factual accuracy, critical-issue recall, false-block rate, evidence traceability, calibration, latency, and cost. Keep a challenger in shadow mode until it beats the incumbent on a predeclared benchmark without regressing safety-critical metrics.
