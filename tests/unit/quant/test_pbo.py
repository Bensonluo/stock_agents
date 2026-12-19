"""The walk-forward can estimate the probability of backtest overfitting.

Bailey, Borwein, López de Prado and Zhu (2017) split a matrix of per-block
strategy results every way into two halves of equal size, pick the strategy
with the better in-sample half, and read where that strategy ranks in the
other half: the probability of backtest overfitting is the share of splits in
which it ranks in the lower half out of sample.
"""

from __future__ import annotations

import numpy as np
import pytest

from app.quant.backtest.pbo import probability_of_backtest_overfitting
from app.quant.backtest.walkforward import run_purged_walk_forward
from tests.unit.quant.rules_api_support import UNIVERSE, synthetic_cn_panel

CANDIDATES = {"dual_momentum": "dual_momentum", "mean_reversion": "mean_reversion"}


def _factories() -> dict:
    from app.quant.service import _candidate_factory

    return {name: _candidate_factory(name) for name in CANDIDATES}


class TestProbabilityOfBacktestOverfitting:
    def test_a_strategy_that_holds_up_out_of_sample_gives_zero(self):
        matrix = np.array([[2.0, 0.5], [1.5, 0.2], [1.8, 0.4], [1.2, 0.1]])

        reading = probability_of_backtest_overfitting(matrix)

        assert reading["pbo"] == 0.0
        assert reading["combinations"] == 3
        assert reading["blocks"] == 4
        assert reading["strategies"] == 2

    def test_a_strategy_that_only_looked_good_in_sample_gives_one(self):
        matrix = np.array([[2.0, -2.0], [2.0, -2.0], [-3.0, 3.0], [-1.0, 1.0]])

        reading = probability_of_backtest_overfitting(matrix)

        assert reading["pbo"] == 1.0

    def test_one_of_three_splits_names_a_lower_half_winner(self):
        matrix = np.array([[4.0, 0.0, -2.0], [5.0, 0.0, -2.0], [-1.0, 3.0, -2.0], [0.0, 4.0, -2.0]])

        reading = probability_of_backtest_overfitting(matrix)
        assert reading["pbo"] == pytest.approx(1 / 3)
        assert reading["median_logit"] is not None

    def test_an_odd_number_of_blocks_leaves_the_earliest_out_and_says_so(self):
        even = np.array([[2.0, 0.5], [1.5, 0.2], [1.8, 0.4], [1.2, 0.1]])
        odd = np.vstack([even, [[9.0, -9.0]]])

        reading = probability_of_backtest_overfitting(odd)

        assert reading["blocks"] == 4
        assert reading["blocks_left_out"] == 1
        assert reading["pbo"] == 0.0

    def test_more_blocks_than_the_cap_reads_the_latest_and_says_how_many_it_left(self):
        # Fourteen blocks read the same as their latest twelve, not as their first twelve.
        rng = np.random.default_rng(7)
        matrix = rng.normal(size=(14, 3))

        reading = probability_of_backtest_overfitting(matrix)

        assert reading["blocks"] == 12
        assert reading["blocks_left_out"] == 2
        assert reading["pbo"] == probability_of_backtest_overfitting(matrix[-12:])["pbo"]
        assert reading["pbo"] != probability_of_backtest_overfitting(matrix[:12])["pbo"]

    def test_fewer_than_four_blocks_reads_nothing(self):
        assert probability_of_backtest_overfitting(np.ones((3, 2))) is None
        assert probability_of_backtest_overfitting(np.ones((4, 1))) is None

    def test_a_strategy_without_a_reading_in_a_block_takes_part_in_no_split(self):
        # b holds the larger results where it has one, and is still never the winner.
        matrix = np.array(
            [[2.0, np.nan, 0.5], [1.5, 9.0, 0.2], [1.8, np.nan, 0.4], [1.2, 9.0, 0.1]]
        )

        reading = probability_of_backtest_overfitting(matrix)

        assert reading["strategies"] == 2
        assert reading["pbo"] == 0.0

    def test_one_strategy_alone_is_no_selection(self):
        assert probability_of_backtest_overfitting(np.array([[1.0], [2.0], [3.0], [4.0]])) is None


class TestWalkForwardCarriesTheReading:
    def test_asked_for_it_runs_every_candidate_out_of_sample(self):
        panel = synthetic_cn_panel(n_bars=280)

        res = run_purged_walk_forward(panel, _factories(), wf_config=_config(), estimate_pbo=True)

        assert len(res.candidate_test_sharpes) == len(res.folds)
        for fold_sharpes in res.candidate_test_sharpes:
            assert set(fold_sharpes) == set(CANDIDATES)
        assert res.pbo is not None
        assert res.pbo["blocks"] == len(res.folds) - (len(res.folds) % 2)
        assert 0.0 <= res.pbo["pbo"] <= 1.0

    def test_not_asked_for_it_runs_no_candidate_more(self):
        panel = synthetic_cn_panel(n_bars=280)

        res = run_purged_walk_forward(panel, _factories(), wf_config=_config())

        assert res.candidate_test_sharpes == []
        assert res.pbo is None


def _config():
    from app.quant.backtest.walkforward import PurgedWalkForwardConfig

    return PurgedWalkForwardConfig(
        train_bars=60, test_bars=50, purge_bars=5, embargo_bars=5, rebalance_freq="weekly"
    )


class TestTheRequestAndTheResponse:
    def _post(self, client, **fields) -> dict:
        body = {
            "universe": UNIVERSE,
            "candidates": list(CANDIDATES),
            "train_bars": 60,
            "test_bars": 50,
            **fields,
        }
        resp = client.post("/api/quant/walkforward", json=body)
        assert resp.status_code == 200, resp.text
        return resp.json()

    def test_a_request_that_asks_for_it_gets_the_reading(self, walkforward_rules_client):
        reading = self._post(walkforward_rules_client, estimate_pbo=True)["pbo"]

        assert reading is not None
        assert reading["strategies"] == 2
        assert reading["combinations"] >= 1
        assert 0.0 <= reading["pbo"] <= 1.0

    def test_a_request_that_does_not_ask_carries_none_and_the_same_oos_numbers(
        self, walkforward_rules_client
    ):
        plain = self._post(walkforward_rules_client)
        asked = self._post(walkforward_rules_client, estimate_pbo=True)

        assert plain["pbo"] is None
        assert plain["oos_metrics"] == asked["oos_metrics"]
