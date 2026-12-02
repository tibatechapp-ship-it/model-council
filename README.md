# MODEL-COUNCIL

**Structured multi-model deliberation - independent positions, pseudonymised cross-critique, weighted voting, auditable transcripts.**

MODEL-COUNCIL routes one question through a council of independent AI models and returns something far more useful than a single chat completion: a fully auditable deliberation record with preserved original answers, structured disagreement analysis, explicit uncertainty, and a transparent, weighted verdict.

[![CI](https://github.com/tibatechapp-ship-it/model-council/actions/workflows/ci.yml/badge.svg)](https://github.com/tibatechapp-ship-it/model-council/actions/workflows/ci.yml)
[![Python](https://img.shields.io/badge/python-3.11%2B-blue)](pyproject.toml)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)
![Version](https://img.shields.io/badge/version-20.0.0-blueviolet)

---

## Why MODEL-COUNCIL

A single model answer is a claim. A council answer is a structured record of competing claims, critiques, and revisions—not independent evidence or proof:

| Single-model call | MODEL-COUNCIL deliberation |
| --- | --- |
| One answer, no alternatives | Independent positions from every member |
| No cross-examination | Pseudonymised critique rounds |
| Hidden disagreement | Structured disagreement axes with attribution |
| Unstated uncertainty | Explicit per-member confidence + uncertainty report |
| No accountability trail | Verbatim transcript, exportable to Markdown/JSON |
| Vendor lock-in | Provider-neutral: 6 providers, one spec format |

**Design axiom:** model agreement must never be treated as proof of correctness. Consensus is reported as a *lexical similarity score*, never as truth.

## What's new in v20.0.0

The 0.1.0 foundation (Pydantic domain models + CLI skeleton) is now a complete deliberation framework:

- **Four-phase deliberation protocol** - POSITION -> CRITIQUE -> REVISE -> VOTE, with 0-5 configurable rounds; councils are limited to ten members.
- **Pseudonymised cross-critique** - members review `[Member A/B/C]`, never brand names, so popularity cannot bias review.
- **Weighted Borda voting** - self-votes impossible, partial ballots handled, positive-score ties broken transparently; councils with fewer than three members do not receive an artificial winner.
- **Structured disagreement analysis** - token-Jaccard similarity matrix, clustering, per-pair severity, member-reported axes.
- **Six providers** - OpenAI, Anthropic, Google Gemini, OpenRouter, Ollama (local), plus the deterministic offline Echo council (no API keys needed, ever).
- **REST API** - FastAPI service with API-key authentication, process-local rate/concurrency limits, bounded in-memory store, and Markdown transcript endpoint.
- **Full CLI** - `providers`, `ask`, `deliberate`, `demo`, `serve` with JSON mode and transcript export.
- **Automated regression suite, Ruff linting, CI across Python 3.11-3.15, coverage reporting, and dependency vulnerability scanning.**

See [CHANGELOG.md](CHANGELOG.md) for the full release notes.

## Quick start (no API keys required)

```bash
uv sync --locked --extra dev

# The offline demo council - Optimist, Skeptic, Pragmatist personas
model-council demo
```

That's a real, full deliberation: positions, critique round, revisions, vote, disagreement analysis - computed locally in milliseconds by deterministic test-double personas. It exists so you can learn the protocol, run CI, and validate integrations **without spending a token or leaking a secret**.

## Quick start (real providers)

```bash
export OPENAI_API_KEY=...
export ANTHROPIC_API_KEY=...
export GOOGLE_API_KEY=...          # or OPENROUTER_API_KEY=...
# Ollama needs no key: start `ollama serve` locally

model-council deliberate "Should we migrate the billing service to event sourcing?" \
    --members "openai:gpt-4o-mini,anthropic:claude-3-5-haiku-latest,google:gemini-2.0-flash" \
    --rounds 2 \
    --export transcript.md
```

Exit codes: `0` completed, `3` partial (some members failed - errors are recorded, deliberation continued), `4` failed, `2` usage error.

## Python API

```python
from model_council import Council, DeliberationConfig

council = Council.from_specs(
    [
        "openai:gpt-4o-mini",
        "anthropic:claude-3-5-haiku-latest",
        "ollama:llama3.1",        # local model, no key
    ],
    config=DeliberationConfig(rounds=2),
)
result = council.deliberate("Is client-side encryption sufficient for our threat model?")

print(result.winner)              # weighted-Borda winner
print(result.consensus_score)     # lexical similarity in [0, 1]
for item in result.disagreements: # structured disagreement axes
    print(item.axis, item.severity, item.groups)

result.transcript.render_markdown(result.question)  # full audit log
```

Full reference: [docs/CLI.md](docs/CLI.md), [docs/API.md](docs/API.md), [docs/PROTOCOL.md](docs/PROTOCOL.md), [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md), [docs/PROVIDERS.md](docs/PROVIDERS.md).

## The protocol in one table

| Phase | What happens | Guarantees |
| --- | --- | --- |
| **POSITION** | Every member answers independently | No member sees another member's output |
| **CRITIQUE** | Each member reviews the others' answers | Pseudonyms only; per-answer sections; explicit disagreement axes |
| **REVISE** | Each member revises under received critiques | Originals are preserved verbatim, never overwritten |
| **VOTE** | Each member ranks the others' final answers | Self-votes structurally impossible; weighted Borda tally |

Failure semantics: a member that errors in any phase is recorded (phase, message) and excluded from later phases; the session continues and reports `partial`. All members failing reports `failed`. Ignored ballots are kept with a reason.

## REST API

```bash
export MODEL_COUNCIL_API_KEY="$(python -c 'import secrets; print(secrets.token_urlsafe(32))')"
model-council serve --host 127.0.0.1 --port 8000
```

```bash
curl -s localhost:8000/health
curl -s -H "X-API-Key: $MODEL_COUNCIL_API_KEY" localhost:8000/v1/providers
curl -s -X POST localhost:8000/v1/deliberations \
     -H "X-API-Key: $MODEL_COUNCIL_API_KEY" \
     -H 'content-type: application/json' \
     -d '{"question": "Should we adopt weekly council reviews?", "rounds": 1}'
curl -s -H "X-API-Key: $MODEL_COUNCIL_API_KEY" \
     localhost:8000/v1/deliberations/<id>/transcript.md -o transcript.md
```

OpenAPI and interactive docs routes are disabled in this minimal authenticated deployment. Credentials are read from the **server environment only** - never from request bodies, never echoed in responses.

## Security and responsible use

- **Credentials**: provider keys are sent only to their provider endpoints; Gemini uses the `x-goog-api-key` header. Provider URLs, response bodies, and exception details are redacted from errors and transcripts.
- **API access**: all API routes except `/health` require `X-API-Key`; configure `MODEL_COUNCIL_API_KEY` (at least 32 characters). Requests are rate-limited and deliberations are concurrency- and token-budget-limited.
- **Model output is untrusted data.** Transcripts and answers are reproduced verbatim for audit, not executed. MODEL-COUNCIL never runs model-generated commands.
- **No hidden consensus**: agreement is reported as a lexical similarity heuristic and labelled as such. The `EchoProvider` is a deterministic test double - never present its output as real model output.
- **Data retention**: the API store is bounded and process-local by design; there is no database by default.
- Read the full [Security Policy](SECURITY.md) and [docs/PROTOCOL.md](docs/PROTOCOL.md) for threat-model notes.

## Development environment

Requires Python 3.11 or newer. The locked Linux CI matrix currently verifies
Python 3.11.18, 3.12.16, 3.13.18, 3.14.10, and 3.15.2.

```bash
uv sync --locked --extra dev
uv run --locked --extra dev python -m pytest -q
uv run --locked --extra dev ruff check .
```

To install and launch the read-only MCP validation server:

```bash
uv sync --locked --extra mcp --extra tooling
uv run --locked --extra mcp --extra tooling model-council-mcp
```

For Android, use the Termux-specific notes and physical-device diagnostic in
[docs/DEVELOPMENT_ENVIRONMENT.md](docs/DEVELOPMENT_ENVIRONMENT.md). Linux CI
tests 117 cases on Python 3.11-3.15, checks Ruff lint/formatting, and audits
locked dependencies with pip-audit.

## Project layout

```
src/model_council/
├── domain/       # legacy v0.1 Pydantic models (kept for compatibility)
├── providers/    # base + registry + 6 providers (+ deterministic echo)
├── engine/       # config, protocol, voting, evidence retrieval, disagreement, transcripts
├── api/          # FastAPI app, schemas, bounded in-memory store
└── cli/          # argparse CLI + terminal rendering
tests/            # offline tests across all layers
docs/             # architecture, protocol, evidence, providers, API, CLI references
examples/         # runnable scripts
```

## Research and collaboration

We welcome contributions from AI researchers, software engineers, academic institutions, independent laboratories, and open-source communities.

- [Contributing](CONTRIBUTING.md)
- [Research notes](docs/RESEARCH.md)
- [Code of Conduct](CODE_OF_CONDUCT.md)
- [Support](SUPPORT.md)
- [Official announcement](ANNOUNCEMENT.md)

## Citation

If MODEL-COUNCIL supports your research or engineering work, cite it via [CITATION.cff](CITATION.cff) (`v20.0.0`).

## License

MIT - see [LICENSE](LICENSE).
