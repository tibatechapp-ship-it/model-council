"""Private, content-verified storage for oracle review evidence.

This local filesystem backend is intended for a trusted evaluation operator. It
does not authenticate reviewers, encrypt data at rest, or provide multi-host
coordination. Deployments needing those properties must supply a protected
volume or a separately reviewed storage service.
"""

from __future__ import annotations

import hashlib
import hmac
import os
import re
import secrets
import stat
from pathlib import Path

_REFERENCE_PREFIX = "review-artifact://"
_REFERENCE_PATTERN = re.compile(r"^review-artifact://([A-Za-z0-9_-]{32,64})$")
_DIGEST_PATTERN = re.compile(r"^sha256:[a-f0-9]{64}$")
_DEFAULT_MAX_BYTES = 10 * 1024 * 1024


class EvidenceRegistryError(ValueError):
    """Evidence cannot be stored or verified safely."""


class EvidenceNotFoundError(EvidenceRegistryError):
    """The referenced evidence artifact does not exist."""


class EvidenceIntegrityError(EvidenceRegistryError):
    """Stored evidence does not match its declared digest."""


class LocalEvidenceRegistry:
    """Store opaque evidence references in a private, operator-controlled directory."""

    def __init__(self, root: str | Path, *, max_bytes: int = _DEFAULT_MAX_BYTES) -> None:
        if max_bytes < 1:
            raise ValueError("max_bytes must be positive")
        self.root = Path(root).expanduser()
        self.max_bytes = max_bytes
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
        if self.root.is_symlink() or not self.root.is_dir():
            raise EvidenceRegistryError("evidence root must be a real directory, not a symlink")
        try:
            self.root.chmod(0o700)
        except OSError as exc:
            raise EvidenceRegistryError("cannot restrict evidence directory permissions") from exc
        if self.root.stat().st_mode & 0o077:
            raise EvidenceRegistryError("evidence directory permissions are not private")

    def put(self, evidence: bytes) -> tuple[str, str]:
        """Persist bytes without overwrite; return (opaque reference, SHA-256 digest)."""
        if not isinstance(evidence, bytes):
            raise TypeError("evidence must be bytes")
        if not evidence:
            raise EvidenceRegistryError("evidence must not be empty")
        if len(evidence) > self.max_bytes:
            raise EvidenceRegistryError("evidence exceeds configured size limit")

        digest = "sha256:" + hashlib.sha256(evidence).hexdigest()
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
        flags |= getattr(os, "O_NOFOLLOW", 0)
        for _ in range(5):
            token = secrets.token_urlsafe(32)
            if not token[0].isalnum():
                continue
            path = self.root / (token + ".blob")
            try:
                descriptor = os.open(path, flags, 0o600)
            except FileExistsError:
                continue
            except OSError as exc:
                raise EvidenceRegistryError("cannot create evidence artifact safely") from exc
            try:
                with os.fdopen(descriptor, "wb") as stream:
                    stream.write(evidence)
                    stream.flush()
                    os.fsync(stream.fileno())
            except OSError as exc:
                path.unlink(missing_ok=True)
                raise EvidenceRegistryError("cannot persist evidence artifact") from exc
            return _REFERENCE_PREFIX + token, digest
        raise EvidenceRegistryError("could not allocate a unique evidence reference")

    def get(self, reference: str, expected_digest: str) -> bytes:
        """Retrieve an artifact only when its bytes match the supplied SHA-256 digest."""
        match = _REFERENCE_PATTERN.fullmatch(reference) if isinstance(reference, str) else None
        if match is None:
            raise EvidenceRegistryError("invalid opaque evidence reference")
        if not isinstance(expected_digest, str) or not _DIGEST_PATTERN.fullmatch(expected_digest):
            raise EvidenceRegistryError("expected_digest must be a lowercase sha256 digest")

        path = self.root / (match.group(1) + ".blob")
        flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
        try:
            descriptor = os.open(path, flags)
        except FileNotFoundError as exc:
            raise EvidenceNotFoundError("evidence artifact was not found") from exc
        except OSError as exc:
            raise EvidenceRegistryError("cannot open evidence artifact safely") from exc

        try:
            with os.fdopen(descriptor, "rb") as stream:
                metadata = os.fstat(stream.fileno())
                if not stat.S_ISREG(metadata.st_mode) or metadata.st_size > self.max_bytes:
                    raise EvidenceRegistryError("evidence artifact is not a permitted regular file")
                evidence = stream.read(self.max_bytes + 1)
        except OSError as exc:
            raise EvidenceRegistryError("cannot read evidence artifact") from exc
        if not evidence or len(evidence) > self.max_bytes:
            raise EvidenceRegistryError("evidence artifact is empty or exceeds size limit")

        actual_digest = "sha256:" + hashlib.sha256(evidence).hexdigest()
        if not hmac.compare_digest(actual_digest, expected_digest):
            raise EvidenceIntegrityError("evidence artifact digest mismatch")
        return evidence
