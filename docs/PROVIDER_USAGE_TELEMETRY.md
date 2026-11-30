# Provider usage telemetry contract

The provider layer currently returns completion text. This module establishes
a conservative normalization contract for provider-reported usage metadata:

- OpenAI Chat Completions and OpenRouter: `prompt_tokens` /
  `completion_tokens`.
- Anthropic Messages: `input_tokens` / `output_tokens`.
- Google Gemini: `promptTokenCount` / `candidatesTokenCount`.
- Ollama: `prompt_eval_count` / `eval_count`.

Missing counts remain `None`; partial usage is not benchmark-usable. Invalid
counts (negative, boolean, non-integer) are rejected. No tokenizer estimate,
zero substitution, or price estimate is performed. Provider request IDs and
finish reasons are retained only when present in the response body.

## Deliberate scope boundary

This is a normalization contract and parser layer, not yet wired into the
provider completion methods or the benchmark runner. The current HTTP helper
does not preserve response headers, so request IDs available only in headers
are not captured. Cost calculation, retry accounting, end-to-end timing,
cancellation, evidence capture, and sandbox enforcement remain unimplemented.
Parser tests use fixed response fixtures; they do not call live providers.

A benchmark runner must refuse to mark usage complete when the selected
provider does not return both token counts. It must not infer cost without a
versioned pricing source and must not equate declared execution-policy fields
with an enforced sandbox.
