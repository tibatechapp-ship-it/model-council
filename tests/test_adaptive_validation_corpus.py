from benchmarks.first_order_selection.adaptive_validation import (
    VALIDATION_CORPUS,
)
from benchmarks.first_order_selection.run import CORPUS


def test_generated_validation_corpus_is_separate_from_public_tuning_corpus():
    assert len(VALIDATION_CORPUS) >= 10
    assert set(VALIDATION_CORPUS).isdisjoint(CORPUS)
    assert {status for _, status in VALIDATION_CORPUS.values()} == {
        "refutation_found",
        "no_refutation_found",
    }


def test_generated_validation_corpus_contains_multiple_structural_families():
    names = set(VALIDATION_CORPUS)
    assert any("chain" in name for name in names)
    assert any("factoring" in name for name in names)
    assert any("equality" in name for name in names)
    assert any("saturation" in name for name in names)
