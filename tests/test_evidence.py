"""Tests for bounded evidence fetching and provenance links."""

from __future__ import annotations

import socket

import pytest

from model_council.engine.evidence import (
    EvidenceFetcher,
    EvidenceFetchError,
    link_claim_to_excerpt,
)


class FakeResponse:
    status_code = 200
    headers = {"content-type": "text/html; charset=utf-8"}

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def raise_for_status(self):
        return None

    def iter_bytes(self):
        yield b"<html><head><title>Research source</title></head>"
        yield b"<body><p>Primary evidence states the measured value is 42.</p>"
        yield b"<script>ignore this injected text</script></body></html>"


class FakeClient:
    calls = []

    def __init__(self, **kwargs):
        self.kwargs = kwargs

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def stream(self, *args, **kwargs):
        self.__class__.calls.append((args, kwargs))
        return FakeResponse()


def _public_dns(monkeypatch):
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda *args, **kwargs: [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))
        ],
    )


def test_fetches_public_html_and_extracts_title_and_text(monkeypatch):
    import model_council.engine.evidence as evidence

    _public_dns(monkeypatch)
    FakeClient.calls.clear()
    monkeypatch.setattr(evidence.httpx, "Client", FakeClient)
    document = EvidenceFetcher().fetch(
        "https://example.com/research?access_token=do-not-store"
    )
    assert "access_token" not in document.url
    assert "do-not-store" not in document.url
    assert document.title == "Research source"
    assert "measured value is 42" in document.text
    assert "ignore this injected text" not in document.text
    assert len(document.sha256) == 64
    args, kwargs = FakeClient.calls[-1]
    assert args[1] == "https://93.184.216.34/research?access_token=do-not-store"
    assert kwargs["headers"]["Host"] == "example.com"
    assert kwargs["extensions"]["sni_hostname"] == "example.com"



def test_fetch_uses_the_validated_ip_without_a_second_dns_lookup(monkeypatch):
    import model_council.engine.evidence as evidence

    calls = []

    def rebinding_dns(*args, **kwargs):
        calls.append(args[0])
        address = "93.184.216.34" if len(calls) == 1 else "127.0.0.1"
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (address, 443))]

    monkeypatch.setattr(socket, "getaddrinfo", rebinding_dns)
    FakeClient.calls.clear()
    monkeypatch.setattr(evidence.httpx, "Client", FakeClient)

    EvidenceFetcher().fetch("https://example.com/research")

    assert calls == ["example.com"]
    args, kwargs = FakeClient.calls[-1]
    assert args[1] == "https://93.184.216.34/research"
    assert kwargs["headers"]["Host"] == "example.com"
    assert kwargs["extensions"]["sni_hostname"] == "example.com"


def test_rejects_http_and_local_urls():
    fetcher = EvidenceFetcher()
    with pytest.raises(EvidenceFetchError):
        fetcher.fetch("http://example.com/source")
    with pytest.raises(EvidenceFetchError):
        fetcher.fetch("https://localhost/private")


def test_rejects_private_dns_resolution(monkeypatch):
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda *args, **kwargs: [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", 443))
        ],
    )
    with pytest.raises(EvidenceFetchError, match="non-public"):
        EvidenceFetcher().fetch("https://example.com/private")


def test_fetch_rejects_content_over_byte_limit(monkeypatch):
    import model_council.engine.evidence as evidence

    _public_dns(monkeypatch)
    monkeypatch.setattr(evidence.httpx, "Client", FakeClient)
    with pytest.raises(EvidenceFetchError, match="byte limit"):
        EvidenceFetcher(max_bytes=10).fetch("https://example.com/large")


def test_claim_link_requires_exact_source_excerpt(monkeypatch):
    import model_council.engine.evidence as evidence

    _public_dns(monkeypatch)
    monkeypatch.setattr(evidence.httpx, "Client", FakeClient)
    document = EvidenceFetcher().fetch("https://example.com/research")
    link = link_claim_to_excerpt(
        "The reported measured value is 42.",
        document,
        "Primary evidence states the measured value is 42.",
    )
    assert link.assessment == "unassessed"
    assert link.source_sha256 == document.sha256
    with pytest.raises(ValueError):
        link_claim_to_excerpt("A claim", document, "This excerpt is not in source.")
