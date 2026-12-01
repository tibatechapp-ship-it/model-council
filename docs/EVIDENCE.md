# Evidence Retrieval Stage (initial boundary)

MODEL-COUNCIL deliberation is not evidence verification. This initial module
adds a separate, opt-in source retrieval and provenance boundary:

- Fetches public HTTPS HTML/plain-text sources with a timeout and byte cap.
- Rejects non-HTTPS URLs, local hostnames, non-public DNS results, redirects,
  and unsupported content types.
- Records a query-stripped source URL, extracted title/text, fetch time,
  content type, and SHA-256 of the fetched bytes so query credentials are
  not persisted in provenance metadata.
- Allows a claim to be linked to an exact excerpt present in a fetched source.

## Important limitation

A source excerpt being present is **not** proof that it supports or refutes a
claim. ClaimEvidenceLink.assessment remains "unassessed". There is no
semantic entailment model, source-authority ranking, contradiction analysis,
or independent fact-checking in this stage. Those require separate evaluators
and adversarial benchmark cases before the product can claim evidence
verification.

The DNS check is a best-effort SSRF mitigation because the HTTP client performs
its own connection resolution. Deployments must additionally enforce outbound
network policy (deny loopback, private, link-local, and metadata-service ranges).
