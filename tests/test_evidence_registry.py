from __future__ import annotations

import hashlib
import os
import stat

import pytest

from model_council.evaluation.evidence_registry import (
    EvidenceIntegrityError,
    EvidenceNotFoundError,
    EvidenceRegistryError,
    LocalEvidenceRegistry,
)


def test_put_and_get_returns_same_bytes_and_sha256(tmp_path):
    registry = LocalEvidenceRegistry(tmp_path / "private")
    evidence = b"reviewed by independent evaluator"
    reference, digest = registry.put(evidence)

    assert reference.startswith("review-artifact://")
    assert digest == "sha256:" + hashlib.sha256(evidence).hexdigest()
    assert registry.get(reference, digest) == evidence


def test_registry_directory_and_artifact_permissions_are_private(tmp_path):
    registry = LocalEvidenceRegistry(tmp_path / "private")
    reference, _ = registry.put(b"private evidence")
    artifact = registry.root / (reference.removeprefix("review-artifact://") + ".blob")

    assert stat.S_IMODE(registry.root.stat().st_mode) == 0o700
    assert stat.S_IMODE(artifact.stat().st_mode) == 0o600


def test_get_rejects_tampered_evidence(tmp_path):
    registry = LocalEvidenceRegistry(tmp_path / "private")
    reference, digest = registry.put(b"original evidence")
    artifact = registry.root / (reference.removeprefix("review-artifact://") + ".blob")
    artifact.write_bytes(b"tampered evidence")

    with pytest.raises(EvidenceIntegrityError, match="digest mismatch"):
        registry.get(reference, digest)


@pytest.mark.parametrize("reference", [
    "../secret",
    "review-artifact://../../secret",
    "https://example.invalid/evidence",
    "review-artifact://short",
])
def test_get_rejects_non_opaque_references(tmp_path, reference):
    registry = LocalEvidenceRegistry(tmp_path / "private")
    with pytest.raises(EvidenceRegistryError, match="invalid opaque"):
        registry.get(reference, "sha256:" + "a" * 64)


def test_get_rejects_invalid_digest(tmp_path):
    registry = LocalEvidenceRegistry(tmp_path / "private")
    reference, _ = registry.put(b"evidence")
    with pytest.raises(EvidenceRegistryError, match="lowercase sha256"):
        registry.get(reference, "not-a-digest")


def test_get_reports_missing_artifact(tmp_path):
    registry = LocalEvidenceRegistry(tmp_path / "private")
    reference = "review-artifact://" + "A" * 43
    with pytest.raises(EvidenceNotFoundError, match="not found"):
        registry.get(reference, "sha256:" + "a" * 64)


def test_put_rejects_empty_and_oversized_payloads(tmp_path):
    registry = LocalEvidenceRegistry(tmp_path / "private", max_bytes=4)
    with pytest.raises(EvidenceRegistryError, match="must not be empty"):
        registry.put(b"")
    with pytest.raises(EvidenceRegistryError, match="size limit"):
        registry.put(b"12345")


def test_registry_rejects_symlink_root(tmp_path):
    real = tmp_path / "real"
    real.mkdir()
    link = tmp_path / "link"
    link.symlink_to(real, target_is_directory=True)
    with pytest.raises(EvidenceRegistryError, match="not a symlink"):
        LocalEvidenceRegistry(link)
