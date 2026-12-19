import pytest

from app.quant.backtest.wfe import walk_forward_efficiency


def _fold(train, oos, train_bars=160, test_bars=60):
    return {
        "train_return": train,
        "test_return": oos,
        "train_bars": train_bars,
        "test_bars": test_bars,
    }


class TestWalkForwardEfficiency:
    def test_reads_nothing_without_folds(self):
        assert walk_forward_efficiency([]) is None
        assert walk_forward_efficiency([_fold(None, 0.02)]) is None

    def test_is_the_fold_ratio_of_per_bar_out_of_sample_to_in_sample_return(self):
        # Train 160 bars at 8 %, test 60 bars at 3 %: per bar 0.0005 against 0.0002.
        reading = walk_forward_efficiency([_fold(0.08, 0.03)])
        assert reading["ratio"] == pytest.approx((0.03 / 60) / (0.08 / 160), rel=1e-12)
        assert reading["folds_read"] == 1
        assert reading["folds_total"] == 1

    def test_a_longer_train_window_does_not_flatter_the_ratio(self):
        short = walk_forward_efficiency([_fold(0.04, 0.03, train_bars=80)])
        long = walk_forward_efficiency([_fold(0.08, 0.03, train_bars=160)])
        assert short["ratio"] == pytest.approx(long["ratio"], rel=1e-12)

    def test_reads_the_median_fold_so_one_fold_cannot_carry_it(self):
        folds = [_fold(0.08, 0.03), _fold(0.08, 0.015), _fold(0.08, 0.12)]
        ratios = sorted((f["test_return"] / 60) / (f["train_return"] / 160) for f in folds)
        assert walk_forward_efficiency(folds)["ratio"] == pytest.approx(ratios[1], rel=1e-12)

    def test_leaves_out_a_fold_whose_winner_did_not_make_money_in_sample(self):
        reading = walk_forward_efficiency(
            [_fold(-0.08, 0.03), _fold(0.0, 0.03), _fold(0.08, float("nan")), _fold(0.08, 0.03)]
        )
        assert reading["folds_read"] == 1
        assert reading["folds_total"] == 4
        assert reading["ratio"] == pytest.approx((0.03 / 60) / (0.08 / 160), rel=1e-12)

    def test_a_loss_out_of_sample_reads_below_zero(self):
        reading = walk_forward_efficiency([_fold(0.08, -0.03)])
        assert reading["ratio"] < 0
