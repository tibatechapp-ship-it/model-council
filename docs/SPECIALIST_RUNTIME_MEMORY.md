# Specialist Runtime and Project Memory

## What is now executable

The specialist runtime routes a validated `TaskSpec`, creates provider
instances through the existing `ProviderRegistry`, calls the configured
specialists, and then invokes the independent-review role with the other
specialists' outputs. Provider assignments are explicit per role. The runtime
uses the existing provider adapters and a dedicated `INTELLIGENCE` task kind.

The runtime does not run shell commands, execute generated code, browse the
network, or certify correctness. Provider completion means only that a model
returned text. The independent reviewer is still a model-based reviewer, not
a proof checker.

## Project memory

`ProjectMemoryStore` persists records in SQLite with:
- strict project separation;
- source reference and source version;
- explicit trust level;
- content hash deduplication;
- dependency keys and invalidation;
- bounded lexical retrieval;
- schema versioning and safe rejection of newer unknown schemas;
- task records and ordered checkpoints;
- explicit interrupted-task recovery that marks abandoned work `needs_review` and never replays provider calls.

Only `user_confirmed` and `verified` memories enter trusted retrieval by
default. Model-generated specialist outputs are stored in the task trace, not
automatically promoted to trusted memory. Callers must explicitly add
approved memories through `remember`.

SQLite provides local persistence, not encryption, distributed coordination,
tamper resistance, or multi-host guarantees. The store rejects a symlink at the
database path and restricts the database file to owner-only permissions on
POSIX systems; the host must still protect its parent directory and backups.

## Provider independence and failure

Provider-family reuse between the independent reviewer and producer roles
creates an explicit warning. Different model names under one provider do not
prove independent training data or reasoning. The runtime records timeouts and
provider failures as non-success states and never upgrades them to completed
work.

## Human authority and execution boundary

High/critical risk tasks retain the human decision gate in the task plan.
In addition, every `needs_review` or `failed` runtime result now sets
`human_gate_required=true`, even when the original routing plan did not require
a gate. The runtime does not interpret a gate as approval. No tool execution is
authorized by a specialist response. A future execution adapter must have
explicit allowlists, isolation, resource limits, captured outputs, and a
separate human approval path.

## Remaining capability work

- tool adapters for symbolic/numerical math and formal proof;
- isolated code execution and test evidence;
- persistent semantic/vector retrieval and source-change indexing;
- authenticated human approval and durable audit identity;
- cancellation/lease recovery for timed-out background provider calls;
- paired benchmarks against model-only baselines.

## Running the first specialist session

The runtime is exposed through the `agent` CLI command. Supply a provider
assignment for every role selected by the task router:

```bash
model-council agent \
  --project-id geologia \
  --domain mathematics \
  --complexity expert \
  --objective "Analyze a constrained inverse problem and identify numerical stability limits." \
  --providers '{"problem_decomposer":"openai:gpt-4o-mini","mathematics_expert":"anthropic:claude-3-5-haiku-latest","formal_verifier":"google:gemini-2.0-flash","independent_reviewer":"openrouter:openai/gpt-4o-mini"}' \
  --memory-db ~/.model-council/project-memory.sqlite3
```

The exact model identifiers must be supported by the connected providers.
Credentials remain in environment variables used by the existing provider
adapters; never put API keys in the JSON assignment map. A shared provider
namespace for producer and reviewer roles is flagged and results in
`needs_review`, not independent certification. The Echo provider can exercise
the local plumbing offline but is only a deterministic test double.

## Current implementation status

The provider-backed runtime and durable project memory are implemented on
this branch. The current branch head has passed its GitHub CI matrix; this is
code validation, not independent acceptance of the stacked PR chain or proof
of superior reasoning. The deterministic Echo adapter is only a local wiring
test.
