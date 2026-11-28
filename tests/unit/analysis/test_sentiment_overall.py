"""The sentiment overall block must name what it counts.

Live evidence (600519, 2026-11-28): the overall block read
``positive_count: 1, negative_count: 0, neutral_count: 0`` against a
section that analyzed 3 news articles — the counts enumerate SYMBOL
verdicts, not articles, and the name said neither. Readers (and any
consumer diffing the two numbers) had no way to know the denominator.
The fix: symbol-scoped key names plus explicit denominators
(``symbols_analyzed`` / ``articles_analyzed``). The old ``*_count`` keys
had zero consumers repo-wide (grep-verified: producer-only).
"""

from __future__ import annotations

from app.analysis.sentiment import calculate_overall


def _results() -> dict:
    return {
        "AAA": {"score": 40, "article_count": 3},
        "BBB": {"score": -40, "article_count": 2},
        "CCC": {"score": 0, "article_count": 1},
    }


class TestCalculateOverallNamesWhatItCounts:
    def test_counts_are_symbol_scoped(self) -> None:
        overall = calculate_overall(_results())

        assert overall["positive_symbols"] == 1
        assert overall["negative_symbols"] == 1
        assert overall["neutral_symbols"] == 1
        assert "positive_count" not in overall
        assert "negative_count" not in overall
        assert "neutral_count" not in overall

    def test_denominators_ride_the_block(self) -> None:
        overall = calculate_overall(_results())

        assert overall["symbols_analyzed"] == 3
        assert overall["articles_analyzed"] == 6

    def test_missing_article_count_counts_zero(self) -> None:
        overall = calculate_overall({"AAA": {"score": 20}})

        assert overall["symbols_analyzed"] == 1
        assert overall["articles_analyzed"] == 0

    def test_empty_results_keep_the_full_schema(self) -> None:
        """The old empty branch returned a two-key stub — a different shape
        than the populated one. Same convention as everywhere else: the
        schema stays intact on the zero-evidence path."""
        overall = calculate_overall({})

        assert overall["sentiment"] == "neutral"
        assert overall["score"] == 0
        assert overall["symbols_analyzed"] == 0
        assert overall["articles_analyzed"] == 0
        assert overall["positive_symbols"] == 0
        assert overall["negative_symbols"] == 0
        assert overall["neutral_symbols"] == 0

    def test_verdict_bands_unchanged(self) -> None:
        assert (
            calculate_overall({"A": {"score": 40, "article_count": 1}})["sentiment"] == "positive"
        )
        assert (
            calculate_overall({"A": {"score": -40, "article_count": 1}})["sentiment"] == "negative"
        )
        assert calculate_overall({"A": {"score": 10, "article_count": 1}})["sentiment"] == "neutral"
