"""The parameter plateau reading of a walk-forward fold (Pardo's plateau test)."""

from __future__ import annotations

from typing import Any

from app.backtest.walkforward import _aggregate, plateau_share


def _results(scores: dict[tuple[int, int], float | None]) -> list[dict[str, Any]]:
    return [
        {"params": {"a": a, "b": b}, "score": score, "sharpe": score}
        for (a, b), score in scores.items()
    ]


GRID = {"a": [1, 2, 3], "b": [10, 20]}


class TestPlateauShare:
    def test_counts_the_one_step_neighbours_that_score_near_the_winner(self) -> None:
        results = _results(
            {
                (2, 10): 2.0,
                (1, 10): 1.9,
                (3, 10): 0.2,
                (2, 20): 1.85,
                (1, 20): 0.3,
                (3, 20): 0.1,
            }
        )

        # range 1.8, band 2.0 - 0.2 * 1.8 = 1.64: the left and the upper neighbours
        assert plateau_share(results, GRID) == 2 / 3

    def test_a_lone_peak_reads_zero(self) -> None:
        results = _results(
            {(2, 10): 2.0, (1, 10): 0.1, (3, 10): 0.1, (2, 20): 0.0, (1, 20): 0.5, (3, 20): 0.2}
        )

        assert plateau_share(results, GRID) == 0.0

    def test_a_flat_surface_reads_one(self) -> None:
        assert plateau_share(_results({(1, 10): 1.0, (2, 10): 1.0, (2, 20): 1.0}), GRID) == 1.0

    def test_a_neighbour_without_a_score_is_not_near(self) -> None:
        # range 1.0, band 1.8: only the left neighbour is near; the one without
        # a score counts as a neighbour that is not
        results = _results({(2, 10): 2.0, (1, 10): 1.9, (3, 10): None, (2, 20): 1.0})
        assert plateau_share(results, GRID) == 1 / 3

    def test_a_single_configuration_states_nothing(self) -> None:
        assert plateau_share(_results({(1, 10): 1.0}), {"a": [1], "b": [10]}) is None
        assert plateau_share([], GRID) is None


class TestAggregate:
    @staticmethod
    def _window(results: list[dict[str, Any]], chosen: dict[str, int]) -> dict[str, Any]:
        return {
            "chosen_params": chosen,
            "plateau_share": plateau_share(results, GRID),
            "train_results": results,
            "test_metrics": {"total_return": 0.01, "sharpe": 1.0},
            "test_return": 0.01,
            "test_start": "2024-01-01",
            "test_end": "2024-03-01",
        }

    def test_states_each_folds_share_and_their_mean(self) -> None:
        peak = _results({(2, 10): 2.0, (1, 10): 0.1, (3, 10): 0.1, (2, 20): 0.0})
        flat = _results({(2, 10): 1.0, (1, 10): 1.0, (3, 10): 1.0, (2, 20): 1.0})
        windows = [self._window(peak, {"a": 2, "b": 10}), self._window(flat, {"a": 2, "b": 10})]

        aggregate = _aggregate(windows, GRID, [0.01, 0.01], [2.0, 1.0], 6)

        assert [w["plateau_share"] for w in windows] == [0.0, 1.0]
        assert aggregate["plateau_mean"] == 0.5
        assert aggregate["plateau_band"] == 0.2

    def test_a_single_configuration_reads_no_mean(self) -> None:
        windows = [self._window(_results({(1, 10): 1.0}), {"a": 1, "b": 10})]

        aggregate = _aggregate(windows, {"a": [1], "b": [10]}, [0.01], [1.0], 1)

        assert windows[0]["plateau_share"] is None
        assert aggregate["plateau_mean"] is None
