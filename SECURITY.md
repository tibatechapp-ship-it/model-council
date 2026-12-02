# Security Policy

## Reporting a Vulnerability

Please do not disclose exploitable vulnerabilities in public issues.

Report security concerns privately through the GitHub repository security advisory feature.

## Security Principles

- Provider API keys must remain confidential and must never be placed in URL query strings.
- API routes except /health require X-API-Key configured via MODEL_COUNCIL_API_KEY (minimum 32 characters).
- Secrets must never appear in logs, exception messages, transcripts, or model-to-model messages.
- Provider exception details and response bodies are redacted before entering deliberation results.
- Model outputs are untrusted data.
- Model-generated commands must never execute automatically.
- Static analysis must remain read-only by default.
- External provider requests must respect timeouts and budget limits.
- API requests are rate-limited, concurrency-limited, and bounded by member and estimated-token ceilings.
- Evidence retrieval accepts public HTTPS sources only, rejects redirects and non-public DNS results, pins the connection to the validated IP while preserving Host/TLS SNI, and caps downloaded bytes. Deployments should still apply network-level egress controls as defense in depth.

## Scope

Security reports concerning authentication, authorization, credential handling, data exposure, unsafe execution, and API vulnerabilities are welcome.
