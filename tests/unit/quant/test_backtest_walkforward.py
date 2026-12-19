"""Tests for Purged & Embargoed Walk-Forward validation and Deflated Sharpe Ratio."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from app.backtest.costs import US_STOCK
from app.quant.backtest.engine import PortfolioBacktestConfig
from app.quant.backtest.walkforward import (
    PurgedWalkForwardConfig,
    generate_purged_splits,
    run_purged_walk_forward,
)
from app.quant.data.panel import MarketPanel
from app.quant.strategies.cross_sectional import CrossSectionalFactorStrategy
from app.quant.strategies.defensive import DefensiveRiskStrategy


def _synthetic_wf_panel(n_bars: int = 380, seed: int = 99) -> MarketPanel:
    rng = np.random.default_rng(seed)
    dates = pd.bdate_range("2023-01-03", periods=n_bars)
    symbols = ["S0", "S1", "S2", "S3", "S4", "S5"]
    sectors = {
        "S0": "Tech",
        "S1": "Tech",
        "S2": "Finance",
        "S3": "Finance",
        "S4": "Utilities",
        "S5": "Utilities",
    }
    frames = {}
    for i, sym in enumerate(symbols):
        r = rng.normal(0.0007 - 0.0002 * i, 0.010 + 0.003 * i, size=n_bars)
        c = 100.0 * np.exp(np.cumsum(r))
        frames[sym] = pd.DataFrame(
            {
                "open": c,
                "high": c * 1.01,
                "low": c * 0.99,
                "close": c,
                "volume": np.full(n_bars, 2_000_000.0),
            },
            index=dates,
        )
    bm = pd.Series(4000.0 * np.exp(np.cumsum(rng.normal(0.0003, 0.009, size=n_bars))), index=dates)
    return MarketPanel.from_symbol_frames(frames, market="us", sectors=sectors, benchmark=bm)


class TestPurgedSplits:
    def test_splits_enforce_strict_purge_and_embargo_gaps(self):
        cfg = PurgedWalkForwardConfig(
            train_bars=120,
            test_bars=40,
            purge_bars=5,
            embargo_bars=7,
            expanding=False,
        )
        splits = generate_purged_splits(n_bars=320, config=cfg)
        assert len(splits) >= 3
        for sp in splits:
            # Train strictly precedes test by at least purge_bars
            assert sp.test_start - sp.train_end >= cfg.purge_bars
            assert sp.train_end - sp.train_start == cfg.train_bars
            assert sp.test_end - sp.test_start == cfg.test_bars

        # Non-overlapping test windows advance by at least test_bars + embargo_bars
        for prev, nxt in zip(splits, splits[1:], strict=False):
            assert nxt.test_start >= prev.test_end + cfg.embargo_bars

    def test_expanding_mode_keeps_train_start_at_zero(self):
        cfg = PurgedWalkForwardConfig(
            train_bars=120,
            test_bars=40,
            purge_bars=5,
            embargo_bars=5,
            expanding=True,
        )
        splits = generate_purged_splits(n_bars=300, config=cfg)
        assert len(splits) >= 3
        assert all(sp.train_start == 0 for sp in splits)
        assert splits[1].train_end > splits[0].train_end


class TestPurgedWalkForwardValidation:
    def test_selects_strictly_on_train_and_computes_oos_metrics_and_dsr(self):
        panel = _synthetic_wf_panel(n_bars=380, seed=99)
        candidates = {
            "cs_mom": lambda: CrossSectionalFactorStrategy(
                name="cs_mom",
                factor_names=("momentum_6_1",),
                top_k=3,
                weighting="inv_vol",
                min_history=90,
            ),
            "cs_lowvol": lambda: CrossSectionalFactorStrategy(
                name="cs_lowvol",
                factor_names=("low_volatility_60d",),
                top_k=3,
                weighting="inv_vol",
                min_history=90,
            ),
            "def_hrp": lambda: DefensiveRiskStrategy(
                name="def_hrp",
                cov_window=60,
                method="hrp",
                target_vol=0.10,
            ),
        }
        wf_cfg = PurgedWalkForwardConfig(
            train_bars=180,
            test_bars=60,
            purge_bars=5,
            embargo_bars=5,
            rebalance_freq="monthly",
        )
        bt_cfg = PortfolioBacktestConfig(initial_cash=500_000.0, cost_model=US_STOCK)

        res = run_purged_walk_forward(panel, candidates, wf_config=wf_cfg, bt_config=bt_cfg)

        assert len(res.folds) >= 2
        assert len(res.oos_equity) >= 100
        assert res.oos_metrics["sharpe"] is not None
        assert res.configs_tested == 3
        assert res.folds[0]["status"] == "no_eligible_candidate"
        assert any(f["status"] == "ok" for f in res.folds)
        assert len(res.trial_sharpes) > 0
        assert res.deflated_sharpe is None

        # Zero test-period leakage check: scrambling the test period of fold 0
        # must NOT change which candidate won on fold 0's train window.
        fold0 = next(fold for fold in res.folds if fold["status"] == "ok")
        test_start_ts = pd.Timestamp(fold0["test_start"])
        mutated_close = panel.close.copy()
        mutated_close.loc[test_start_ts:, "S0"] *= 0.2
        mutated_open = panel.open.copy()
        mutated_open.loc[test_start_ts:, "S0"] *= 0.2
        mutated_panel = MarketPanel(
            open=mutated_open,
            high=panel.high.copy(),
            low=panel.low.copy(),
            close=mutated_close,
            volume=panel.volume.copy(),
            benchmark_close=panel.benchmark_close,
            sectors=dict(panel.sectors),
            market=panel.market,
        )
        res_mut = run_purged_walk_forward(
            mutated_panel, candidates, wf_config=wf_cfg, bt_config=bt_cfg
        )
        assert res_mut.folds[fold0["fold"]]["selected_candidate"] == fold0["selected_candidate"]
        assert res_mut.folds[fold0["fold"]]["train_sharpe"] == pytest.approx(fold0["train_sharpe"], abs=1e-9)
