"""Source retrieval and provenance primitives for a separate evidence stage.

This module fetches public HTTPS documents and binds claims to exact excerpts.
It deliberately does not infer whether an excerpt semantically supports a claim.
"""

from __future__ import annotations

import hashlib
import html
import ipaddress
import socket
from datetime import datetime, timezone
from html.parser import HTMLParser
from urllib.parse import urlsplit

import httpx
from pydantic import BaseModel, Field


class EvidenceFetchError(ValueError):
    """Raised when a source cannot be fetched safely and reproducibly."""


class EvidenceDocument(BaseModel):
    url: str
    title: str = ""
    content_type: str
    sha256: str
    text: str
    fetched_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class ClaimEvidenceLink(BaseModel):
    claim: str
    source_sha256: str
    source_url: str
    excerpt: str
    assessment: str = "unassessed"


class _TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.title = ""
        self._in_title = False
        self._ignored = 0
        self._parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() in {"script", "style", "noscript"}:
            self._ignored += 1
        if tag.lower() == "title":
            self._in_title = True

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() in {"script", "style", "noscript"} and self._ignored:
            self._ignored -= 1
        if tag.lower() == "title":
            self._in_title = False

    def handle_data(self, data: str) -> None:
        value = " ".join(data.split())
        if not value:
            return
        if self._in_title:
            self.title += value + " "
        if not self._ignored:
            self._parts.append(value)

    @property
    def text(self) -> str:
        return " ".join(self._parts).strip()


class EvidenceFetcher:
    """Fetch bounded public HTTPS sources with basic SSRF protections."""

    def __init__(self, timeout: float = 10.0, max_bytes: int = 1_000_000):
        if not 0 < timeout <= 20:
            raise ValueError("Evidence timeout must be between 0 and 20 seconds.")
        if not 1 <= max_bytes <= 2_000_000:
            raise ValueError("Evidence max_bytes must be between 1 and 2000000.")
        self.timeout = timeout
        self.max_bytes = max_bytes

    @staticmethod
    def _validate_url(url: str) -> tuple[str, int]:
        parsed = urlsplit(url)
        if (
            parsed.scheme != "https"
            or not parsed.hostname
            or parsed.username
            or parsed.password
            or parsed.port not in (None, 443)
        ):
            raise EvidenceFetchError("Only public HTTPS URLs on port 443 are allowed.")
        host = parsed.hostname.rstrip(".").lower()
        if host in {"localhost", "localhost.localdomain"} or host.endswith(".local"):
            raise EvidenceFetchError("Local hostnames are not valid evidence sources.")
        try:
            addresses = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
        except OSError as exc:
            raise EvidenceFetchError(
                "Evidence source hostname did not resolve."
            ) from exc
        if not addresses:
            raise EvidenceFetchError("Evidence source hostname did not resolve.")
        for address in addresses:
            ip = ipaddress.ip_address(address[4][0])
            if not ip.is_global:
                raise EvidenceFetchError(
                    "Evidence source resolves to a non-public address."
                )
        return host, 443

    def fetch(self, url: str) -> EvidenceDocument:
        self._validate_url(url)
        chunks: list[bytes] = []
        total = 0
        try:
            with httpx.Client(
                timeout=self.timeout,
                follow_redirects=False,
                trust_env=False,
            ) as client:
                with client.stream(
                    "GET",
                    url,
                    headers={"Accept": "text/html, text/plain, application/xhtml+xml"},
                ) as response:
                    if 300 <= response.status_code < 400:
                        raise EvidenceFetchError("Evidence redirects are not followed.")
                    response.raise_for_status()
                    content_type = (
                        response.headers.get("content-type", "")
                        .split(";")[0]
                        .strip()
                        .lower()
                    )
                    if content_type not in {
                        "text/html", "text/plain", "application/xhtml+xml"
                    }:
                        raise EvidenceFetchError("Unsupported evidence content type.")
                    for chunk in response.iter_bytes():
                        total += len(chunk)
                        if total > self.max_bytes:
                            raise EvidenceFetchError(
                                "Evidence source exceeds the byte limit."
                            )
                        chunks.append(chunk)
        except EvidenceFetchError:
            raise
        except httpx.HTTPError as exc:
            raise EvidenceFetchError(
                "Evidence source request failed "
                f"({type(exc).__name__}); details redacted."
            ) from exc

        raw = b"".join(chunks)
        decoded = raw.decode("utf-8", errors="replace")
        if content_type in {"text/html", "application/xhtml+xml"}:
            parser = _TextExtractor()
            parser.feed(decoded)
            title = html.unescape(parser.title.strip())
            text = parser.text
        else:
            title = ""
            text = decoded.strip()
        if not text:
            raise EvidenceFetchError("Evidence source contained no extractable text.")
        safe_url = urlsplit(url)._replace(query="", fragment="").geturl()
        return EvidenceDocument(
            url=safe_url,
            title=title,
            content_type=content_type,
            sha256=hashlib.sha256(raw).hexdigest(),
            text=text,
        )


def link_claim_to_excerpt(
    claim: str, source: EvidenceDocument, excerpt: str
) -> ClaimEvidenceLink:
    """Bind a claim to an exact source excerpt without judging its meaning."""
    claim = claim.strip()
    excerpt = excerpt.strip()
    if not claim:
        raise ValueError("Claim must not be empty.")
    if len(excerpt) < 12 or excerpt not in source.text:
        raise ValueError(
            "Excerpt must be at least 12 characters and occur in the source."
        )
    return ClaimEvidenceLink(
        claim=claim,
        source_sha256=source.sha256,
        source_url=source.url,
        excerpt=excerpt,
    )
