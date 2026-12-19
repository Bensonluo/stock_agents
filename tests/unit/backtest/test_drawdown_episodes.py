"""The drawdown episodes of an equity curve: each stretch under water, dated."""

import pandas as pd
import pytest

from app.backtest.metrics import drawdown_episodes


def _equity(values: list[float]) -> pd.Series:
    return pd.Series(values, index=pd.bdate_range("2024-01-01", periods=len(values)), dtype=float)


def _dates(bars: int) -> list[str]:
    return [d.date().isoformat() for d in pd.bdate_range("2024-01-01", periods=bars)]


class TestDrawdownEpisodes:
    def test_each_stretch_under_water_is_one_episode(self):
        d = _dates(10)
        episodes = drawdown_episodes(_equity([100, 110, 99, 95, 105, 111, 100, 90, 85, 95]))

        assert len(episodes) == 2
        # Listed deepest first.
        assert episodes[0] == {
            "peak_date": d[5],
            "trough_date": d[8],
            "recovery_date": None,
            "depth": pytest.approx(1 - 85 / 111, abs=1e-6),
            "bars_to_trough": 3,
            "bars_to_recover": None,
        }
        assert episodes[1] == {
            "peak_date": d[1],
            "trough_date": d[3],
            "recovery_date": d[5],
            "depth": pytest.approx(1 - 95 / 110, abs=1e-6),
            "bars_to_trough": 2,
            "bars_to_recover": 4,
        }

    def test_the_deepest_episodes_are_listed_first_and_the_rest_are_left_out(self):
        episodes = drawdown_episodes(_equity([100, 110, 99, 105, 120, 100, 119, 130, 125, 129]))

        # 120 -> 100 (16.7 %, recovered), 110 -> 99 (10 %, recovered), 130 -> 125.
        assert [round(e["depth"], 4) for e in episodes] == [0.1667, 0.1, 0.0385]
        assert [e["peak_date"] for e in episodes[:2]] == ["2024-01-05", "2024-01-02"]
        assert (
            len(
                drawdown_episodes(_equity([100, 110, 99, 105, 120, 100, 119, 130, 125, 129]), top=2)
            )
            == 2
        )
        assert len(drawdown_episodes(_equity([100, 99, 101] * 4), top=3)) == 3

    def test_a_curve_that_never_fell_has_no_episodes(self):
        assert drawdown_episodes(_equity([100, 101, 102])) == []
        assert drawdown_episodes(_equity([100, 100, 100])) == []
        assert drawdown_episodes(_equity([])) == []

    def test_a_trough_may_be_the_first_bar_after_the_peak(self):
        episodes = drawdown_episodes(_equity([100, 110, 90, 111]))

        assert episodes[0]["bars_to_trough"] == 1
        assert episodes[0]["bars_to_recover"] == 2
        assert episodes[0]["recovery_date"] == "2024-01-04"

    def test_an_index_without_dates_still_names_its_bars(self):
        episodes = drawdown_episodes(pd.Series([100.0, 110.0, 95.0, 111.0]))

        assert episodes[0]["peak_date"] == "1"
        assert episodes[0]["trough_date"] == "2"
