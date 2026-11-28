"""Overview computed context leaves — 52-week band position + volume ratio.

The snapshot already rides ``52_week_high``/``52_week_low``/``volume``/
``avg_volume`` (iteration 252 made the CN volume unit shares, so the pair
is coherent), but the report never SAYS where the price sits in the band
or how today's volume compares to the average — the reader had to do the
arithmetic on raw keys. These are annotation-only computed leaves (same
convention as the earnings window): derived strictly from sibling keys in
the same block, never scored, absent when any input is missing.
"""

from __future__ import annotations

from app.services.report_service import ReportService


def _data(market: dict) -> dict:
    return {
        "symbols": ["TEST"],
        "query": "TEST context leaves",
        "market_data": {"TEST": {"symbol": "TEST", **market}},
    }


def _summary(market: dict) -> dict:
    sections = ReportService.build_sections(_data(market))
    return sections["overview"]["market_summary"]["TEST"]


class TestWeek52Position:
    def test_position_is_band_fraction(self) -> None:
        # Live 600519 shape: 1472.36 in [1151.01, 1568.0] -> 89.4% up the band.
        summary = _summary(
            {
                "current_price": 1472.36,
                "52_week_high": 1568.0,
                "52_week_low": 1151.01,
            }
        )

        assert summary["week_52_position"] == (1472.36 - 1151.01) / (1568.0 - 1151.01)

    def test_missing_band_edges_omit_the_key(self) -> None:
        summary = _summary({"current_price": 1472.36, "52_week_high": 1568.0})

        assert "week_52_position" not in summary

    def test_degenerate_band_omits_the_key(self) -> None:
        # high == low: the fraction is undefined, not zero.
        summary = _summary({"current_price": 100.0, "52_week_high": 100.0, "52_week_low": 100.0})

        assert "week_52_position" not in summary

    def test_price_above_band_reports_over_one(self) -> None:
        # A stale band with a fresh price is information, not an error to
        # clamp: the leaf says the price is making new highs.
        summary = _summary(
            {"current_price": 1600.0, "52_week_high": 1568.0, "52_week_low": 1151.01}
        )

        assert summary["week_52_position"] > 1.0


class TestVolumeRatio:
    def test_ratio_names_its_own_denominator(self) -> None:
        summary = _summary({"volume": 3_980_800, "avg_volume": 3_639_033})

        assert summary["volume_ratio"] == 3_980_800 / 3_639_033

    def test_missing_either_side_omits_the_key(self) -> None:
        assert "volume_ratio" not in _summary({"volume": 3_980_800})
        assert "volume_ratio" not in _summary({"avg_volume": 3_639_033})

    def test_zero_average_omits_the_key(self) -> None:
        summary = _summary({"volume": 3_980_800, "avg_volume": 0})

        assert "volume_ratio" not in summary
