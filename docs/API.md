# REST API Reference (v20.0.0)

Run the server locally:

```bash
export MODEL_COUNCIL_API_KEY="$(python -c 'import secrets; print(secrets.token_urlsafe(32))')"
model-council serve --host 127.0.0.1 --port 8000
```

The API fails closed: every route except `GET /health` returns HTTP 503
until `MODEL_COUNCIL_API_KEY` is configured with at least 32 characters.
Send it in the `X-API-Key` header. Never place it in a URL or request body.
Interactive OpenAPI documentation and the raw schema are disabled in this
minimal authenticated deployment; expose a separately authenticated docs
service only when required.

## Authentication and resource controls

- `GET /health` is public and returns liveness/version only.
- All other routes require a constant-time checked `X-API-Key`.
- Per-client limit: 30 authenticated requests per rolling 60 seconds. The in-process LRU stores at most 4096 client entries; an evicted client starts a fresh window. This is not a distributed rate limiter.
- At most 2 deliberations execute concurrently per process.
- At most 10 council members (pseudonyms A-J).
- API request bounds: rounds 0-2, provider timeout at most 60 seconds,
  max_tokens at most 4096.
- The API rejects requests whose estimated generation budget exceeds
  100000 tokens. This is a conservative token ceiling, **not** a currency
  estimate; provider prices and actual usage vary.
- The result store and rate limiter are process-local. Run a single trusted
  instance or put a shared gateway/rate limiter in front of multiple workers.

## System

### `GET /health`

```json
{"status": "ok", "version": "20.0.0"}
```

### `GET /v1/providers`

Requires `X-API-Key`.

## Deliberations

### `POST /v1/deliberations` -> 201

Requires `X-API-Key`.

| Field | Type | Default | API limit |
| --- | --- | --- | --- |
| `question` | string | required | 3..20000 chars |
| `members` | list[string] | echo demo council | 1..10 specs |
| `rounds` | int | 1 | 0..2 |
| `timeout` | float | 30.0 | greater than 0, at most 60 seconds |
| `temperature` | float | 0.4 | 0..2 |
| `max_tokens` | int | 2048 | 1..4096 per provider call |
| `metadata` | object | `{}` | free-form string map |

```bash
curl -s -X POST localhost:8000/v1/deliberations \
  -H "X-API-Key: $MODEL_COUNCIL_API_KEY" \
  -H 'content-type: application/json' \
  -d '{"question":"Should we adopt weekly council reviews?"}'
```

The response is the full `DeliberationResult`. Check `status` for
`completed`, `partial`, or `failed`. HTTP 401 means the key is missing
or invalid; 429 means the per-client rate limit was exceeded; 503 means
the API key is not configured or council capacity is busy; 422 means
request validation or the estimated token ceiling failed.

### Read endpoints

`GET /v1/deliberations`, `GET /v1/deliberations/{council_id}`, and
`GET /v1/deliberations/{council_id}/transcript.md` all require the API key.

## Data handling

- Results live in a bounded, thread-safe, process-local store (capacity 128).
- Provider credentials are read from the server environment only.
- Provider errors do not include raw endpoint URLs or response bodies.
- The rate limiter and concurrency limit are process-local, not distributed.


## Whole-session deadline

The request field `max_duration_seconds` sets a wall-clock deadline for the
complete deliberation (API maximum: 180 seconds; engine maximum: 900 seconds).
The runner stops waiting for unfinished provider calls when the deadline is
reached, discards late results, and reports `deadline_exceeded=true` with a
partial result when earlier phases produced usable answers. Built-in HTTP
providers also receive the remaining time as their per-call timeout.

This is a **soft execution deadline**, not a hard thread-kill guarantee:
Python cannot forcibly terminate a running custom provider thread. A custom
provider that ignores its timeout may continue in the background until it
returns. Production custom providers must implement their own bounded I/O.
