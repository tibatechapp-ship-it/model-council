"""REST API tests via FastAPI's TestClient."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from model_council import __version__
from model_council.api.app import create_app
from model_council.api.store import DeliberationStore

TEST_API_KEY = "test-api-key-that-is-at-least-32-characters-long"


@pytest.fixture()
def client(monkeypatch):
    monkeypatch.setenv("MODEL_COUNCIL_API_KEY", TEST_API_KEY)
    return TestClient(create_app(), headers={"X-API-Key": TEST_API_KEY})


def test_health_is_public(monkeypatch):
    monkeypatch.delenv("MODEL_COUNCIL_API_KEY", raising=False)
    unauthenticated = TestClient(create_app())
    response = unauthenticated.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "version": __version__}


def test_providers_endpoint_requires_auth(monkeypatch):
    monkeypatch.setenv("MODEL_COUNCIL_API_KEY", TEST_API_KEY)
    unauthenticated = TestClient(create_app())
    assert unauthenticated.get("/v1/providers").status_code == 401


def test_api_fails_closed_without_server_key(monkeypatch):
    monkeypatch.delenv("MODEL_COUNCIL_API_KEY", raising=False)
    client = TestClient(create_app())
    assert client.get("/v1/providers").status_code == 503


def test_providers_endpoint(client):
    response = client.get("/v1/providers")
    assert response.status_code == 200
    names = {item["name"] for item in response.json()["providers"]}
    assert {"echo", "openai", "anthropic", "google", "openrouter", "ollama"} <= names


def test_create_and_fetch_deliberation(client):
    created = client.post(
        "/v1/deliberations",
        json={"question": "Should the team adopt a weekly council review?"},
    )
    assert created.status_code == 201
    payload = created.json()
    assert payload["status"] == "completed"
    assert payload["rounds_completed"] == 1
    council_id = payload["council_id"]
    fetched = client.get(f"/v1/deliberations/{council_id}")
    assert fetched.status_code == 200
    assert fetched.json()["council_id"] == council_id


def test_list_deliberations(client):
    client.post("/v1/deliberations", json={"question": "First council question?"})
    listing = client.get("/v1/deliberations")
    assert listing.status_code == 200
    body = listing.json()
    assert body["count"] >= 1
    assert body["deliberations"][0]["question"]


def test_transcript_markdown(client):
    created = client.post(
        "/v1/deliberations", json={"question": "Adopt contract testing before launch?"}
    ).json()
    response = client.get(
        f"/v1/deliberations/{created['council_id']}/transcript.md"
    )
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/plain")
    assert response.text.startswith("# MODEL-COUNCIL Deliberation Transcript")


def test_unknown_deliberation_returns_404(client):
    assert client.get("/v1/deliberations/does-not-exist").status_code == 404
    assert client.get(
        "/v1/deliberations/does-not-exist/transcript.md"
    ).status_code == 404


def test_unknown_provider_returns_400(client):
    response = client.post(
        "/v1/deliberations",
        json={"question": "Valid question?", "members": ["nosuch:model"]},
    )
    assert response.status_code == 400
    assert "Unknown provider" in response.json()["detail"]


def test_validation_errors_return_422(client):
    assert client.post("/v1/deliberations", json={"question": "hi"}).status_code == 422
    assert client.post(
        "/v1/deliberations",
        json={"question": "Valid question?", "rounds": 99},
    ).status_code == 422


def test_member_limit_is_enforced(client):
    response = client.post(
        "/v1/deliberations",
        json={
            "question": "Is the ten member limit enforced?",
            "members": ["echo:optimist"] * 11,
        },
    )
    assert response.status_code == 422


def test_estimated_token_budget_is_enforced(client):
    response = client.post(
        "/v1/deliberations",
        json={
            "question": "Does the request budget cap work?",
            "members": ["echo:optimist"] * 10,
            "rounds": 2,
            "max_tokens": 4096,
        },
    )
    assert response.status_code == 422


def test_rate_limit_is_enforced(monkeypatch):
    monkeypatch.setenv("MODEL_COUNCIL_API_KEY", TEST_API_KEY)
    client = TestClient(create_app(), headers={"X-API-Key": TEST_API_KEY})
    statuses = [client.get("/v1/providers").status_code for _ in range(31)]
    assert statuses[:30] == [200] * 30
    assert statuses[30] == 429



def test_rate_limit_client_state_is_bounded(monkeypatch):
    import model_council.api.app as api_module

    monkeypatch.setenv("MODEL_COUNCIL_API_KEY", TEST_API_KEY)
    monkeypatch.setattr(api_module, "_MAX_RATE_LIMIT_CLIENTS", 2)
    app = create_app()

    for host in ("198.51.100.1", "198.51.100.2", "198.51.100.3"):
        client = TestClient(
            app,
            headers={"X-API-Key": TEST_API_KEY},
            client=(host, 12345),
        )
        assert client.get("/v1/providers").status_code == 200

    # The least-recently-used client was evicted when the third address arrived.
    first_client = TestClient(
        app,
        headers={"X-API-Key": TEST_API_KEY},
        client=("198.51.100.1", 12345),
    )
    assert first_client.get("/v1/providers").status_code == 200


def test_store_capacity_eviction():
    store = DeliberationStore(capacity=2)
    from model_council.engine.results import DeliberationResult

    for index in range(4):
        store.save(
            DeliberationResult(question=f"question {index}", council_id=str(index))
        )
    assert len(store) == 2
    assert store.get("0") is None
    assert store.get("3") is not None



def test_failed_authentication_attempts_are_rate_limited(monkeypatch):
    monkeypatch.setenv("MODEL_COUNCIL_API_KEY", TEST_API_KEY)
    client = TestClient(create_app())
    statuses = [
        client.get("/v1/providers", headers={"X-API-Key": "wrong-key"}).status_code
        for _ in range(11)
    ]
    assert statuses[:10] == [401] * 10
    assert statuses[10] == 429


def test_request_body_size_is_limited(monkeypatch):
    monkeypatch.setenv("MODEL_COUNCIL_API_KEY", TEST_API_KEY)
    client = TestClient(create_app())
    response = client.post(
        "/v1/deliberations",
        content=b"x" * (64 * 1024 + 1),
        headers={"Content-Type": "application/json", "X-API-Key": TEST_API_KEY},
    )
    assert response.status_code == 413


def test_metadata_entry_count_is_limited(client):
    response = client.post(
        "/v1/deliberations",
        json={
            "question": "Does metadata entry count have a bound?",
            "metadata": {f"key-{index}": "value" for index in range(33)},
        },
    )
    assert response.status_code == 422


def test_metadata_key_and_value_lengths_are_limited(client):
    too_long_key = client.post(
        "/v1/deliberations",
        json={
            "question": "Does metadata key length have a bound?",
            "metadata": {"k" * 65: "value"},
        },
    )
    too_long_value = client.post(
        "/v1/deliberations",
        json={
            "question": "Does metadata value length have a bound?",
            "metadata": {"key": "v" * 513},
        },
    )
    assert too_long_key.status_code == 422
    assert too_long_value.status_code == 422
