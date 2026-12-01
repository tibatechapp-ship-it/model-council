# Provider-native completion telemetry

Built-in network adapters now expose `complete_with_metadata()` while retaining
`complete()` as a text-only compatibility method.

## Provider fields

| Provider | Input tokens | Output tokens | Request ID fallback |
| --- | --- | --- | --- |
| OpenAI Chat Completions | `usage.prompt_tokens` | `usage.completion_tokens` | response `id`, then HTTP request-ID header |
| OpenRouter | `usage.prompt_tokens` | `usage.completion_tokens` | response `id`, then HTTP request-ID header |
| Anthropic Messages | `usage.input_tokens` | `usage.output_tokens` | response `id`, then HTTP request-ID header |
| Google Gemini | `usageMetadata.promptTokenCount` | `usageMetadata.candidatesTokenCount` | response `responseId`, then HTTP request-ID header |
| Ollama | `prompt_eval_count` | `eval_count` | not exposed by this adapter |

Missing usage stays `None`. The normalized status is `complete` when both
counts exist, `partial` when exactly one exists, and `unavailable` when neither
exists. Partial values are preserved but are not considered complete. Invalid
token counts fail closed. No tokenizer estimate or zero substitution is performed.

## Important limitations

- Tests use controlled HTTP response fixtures; they are not live provider calls.
- Request IDs are retained from known response-body fields or selected HTTP
  headers. The Ollama `created_at` timestamp is deliberately not mislabeled as
  a request ID.
- Provider token counts are usage reports, not proof of billing amounts.
- Pricing, retry-attempt accounting, end-to-end timing, budget enforcement,
  cancellation, full evidence persistence, and sandboxing are not implemented
  by this change.
- The council runtime is not yet switched to persist these completion objects
  in admitted benchmark run records.

## Council transcript integration

The protocol now calls `complete_with_metadata()` for every phase while
retaining text-only behavior for existing callers. Each corresponding
transcript event records `usage_source`, the explicit `usage_status`
(`complete`, `partial`, or `unavailable`), available input and output token
counts, response/header request ID when supplied, finish reason, and measured
wall-clock duration of that provider call.

The duration is observed by the council around the adapter call; it includes
any retries performed inside the adapter. It is not a provider-side latency
metric and does not expose individual retry attempts. Legacy/custom providers
that implement only `complete()` continue to work and are explicitly recorded
with unavailable usage and no fabricated token counts.

The transcript integration does not add monetary cost, provider identity, or
a sandbox attestation. It is not yet connected to sealed benchmark run-pair
artifacts or Oracle-gated benchmark finalization.
