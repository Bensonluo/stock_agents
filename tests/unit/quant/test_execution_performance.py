"""Unit tests for Paper OMS live performance attribution and benchmark analytics."""

from __future__ import annotations

from datetime import date, timedelta

import numpy as np
import pytest

from app.quant.execution.corporate_actions import CorporateActionEvent
from app.quant.execution.ledger import PaperOMS, QuantLedger
from app.quant.execution.mandate import PaperMandate
from app.quant.execution.models import PortfolioAccount
from app.quant.execution.performance import (
    compute_paper_performance,
    resolve_account_benchmark,
)


def _trading_dates(start: date, count: int) -> list[str]:
    out: list[str] = []
    cur = start
    while len(out) < count:
        if cur.weekday() < 5:
            out.append(cur.isoformat())
        cur += timedelta(days=1)
    return out


class TestResolveAccountBenchmark:
    def _account(self, market: str = "us") -> PortfolioAccount:
        return PortfolioAccount(
            account_id="desk-1",
            name="Desk",
            market=market,  # type: ignore[arg-type]
            initial_cash=100_000.0,
            cash=100_000.0,
            peak_equity=100_000.0,
            kill_switch_active=False,
            positions={},
        )

    def test_precedence_override_mandate_then_market_default(self):
        cn_acct = self._account("cn")
        hk_acct = self._account("hk")
        us_acct = self._account("us")
        cn_mandate = PaperMandate(universe="cn_csi300_leaders")
        us_etf_mandate = PaperMandate(universe="us_sector_etfs")

        assert resolve_account_benchmark(us_acct, us_etf_mandate, override="  xlk ") == (
            "XLK",
            "override",
        )
        assert resolve_account_benchmark(cn_acct, cn_mandate) == (
            "000001.SS",
            "mandate_universe",
        )
        # An index universe is compared with the same benchmark, by name.
        assert resolve_account_benchmark(cn_acct, PaperMandate(universe="cn_csi500_index")) == (
            "000001.SS",
            "mandate_universe",
        )
        # A name that is no universe any more falls back to the market default.
        assert resolve_account_benchmark(cn_acct, PaperMandate(universe="retired_universe")) == (
            "000001.SS",
            "market_default",
        )
        assert resolve_account_benchmark(hk_acct, None) == ("^HSI", "market_default")
        assert resolve_account_benchmark(us_acct, None) == ("^GSPC", "market_default")
        assert resolve_account_benchmark(cn_acct, None) == ("000001.SS", "market_default")


class TestPaperPerformanceAnalytics:
    def test_full_ledger_pnl_bridge_reconciles_across_trades_dividends_and_reverse_split(
        self, tmp_path
    ):
        ledger = QuantLedger(tmp_path / "perf_oms.db")
        ledger.create_account("desk-1", "US Desk", initial_cash=100_000.0, market="us")
        oms = PaperOMS(ledger=ledger)

        # Day 1: buy AAPL (20%) and MSFT (15%) — within default 25% pre-trade single-weight cap
        oms.rebalance_to_weights(
            "desk-1",
            {"AAPL": 0.20, "MSFT": 0.15},
            {"AAPL": 100.0, "MSFT": 200.0},
            rebalance_id="reb-1",
            as_of="2026-01-05",
        )
        # Day 2: AAPL rallies, MSFT dips; mark to market
        oms.mark_to_market("desk-1", {"AAPL": 110.0, "MSFT": 195.0}, as_of="2026-01-06")

        # Day 3: trim AAPL to 10%, exit MSFT completely (realized PnL + friction on both sides)
        oms.rebalance_to_weights(
            "desk-1",
            {"AAPL": 0.10},
            {"AAPL": 112.0, "MSFT": 190.0},
            rebalance_id="reb-2",
            as_of="2026-01-07",
        )

        # Day 4: cash dividend + 1-for-3 reverse split on AAPL (creates fractional cash-in-lieu)
        oms.apply_corporate_actions(
            "desk-1",
            [
                CorporateActionEvent(
                    symbol="AAPL",
                    ex_date="2026-01-08",
                    action_type="dividend",
                    value=2.0,
                    source="manual",
                ),
                CorporateActionEvent(
                    symbol="AAPL",
                    ex_date="2026-01-08",
                    action_type="split",
                    value=1.0 / 3.0,
                    source="manual",
                ),
            ],
            as_of="2026-01-08",
            reference_prices={"AAPL": 330.0},
        )
        oms.mark_to_market("desk-1", {"AAPL": 336.0}, as_of="2026-01-08")

        acct = ledger.get_account("desk-1")
        assert acct is not None
        report = compute_paper_performance(
            account=acct,
            nav_history=ledger.list_nav_history("desk-1"),
            fills=ledger.list_fills("desk-1", limit=1000),
            orders=ledger.list_orders("desk-1", limit=1000),
            corporate_actions=ledger.list_corporate_actions("desk-1", limit=1000),
            benchmark_history={
                "symbol": "^GSPC",
                "dates": ["2026-01-05", "2026-01-06", "2026-01-07", "2026-01-08"],
                "close": [5000.0, 5050.0, 5025.0, 5075.0],
            },
            benchmark_ticker="^GSPC",
            benchmark_source="market_default",
        )

        bridge = report["pnl_bridge"]
        assert bridge["initial_cash"] == pytest.approx(100_000.0)
        assert bridge["current_equity"] == pytest.approx(acct.equity, abs=1e-2)
        assert bridge["dividend_income"] > 0.0
        # Exact accounting identity: realized + unrealized + dividend + split_cash_pnl == total_pnl
        assert bridge["reconciliation_residual"] == pytest.approx(0.0, abs=0.05)

        # Cost attribution reuses canonical transaction-cost decomposition
        costs = report["cost_attribution"]
        assert costs["total_trades_sides"] == 4
        assert costs["total_commission_and_tax"] > 0.0
        assert costs["total_friction"] > 0.0

        # Execution activity counts distinct rebalances and turnover
        activity = report["execution_activity"]
        assert activity["rebalance_count"] == 2
        assert activity["fills_count"] == 4
        assert activity["corporate_actions_count"] == 2
        assert activity["total_turnover"] > 0.0

        # Symbol attribution includes both open (AAPL) and closed (MSFT) names
        by_sym = {row["symbol"]: row for row in report["symbol_attribution"]["items"]}
        assert set(by_sym) == {"AAPL", "MSFT"}
        assert by_sym["AAPL"]["status"] == "open"
        assert by_sym["AAPL"]["dividend_income"] > 0.0
        assert by_sym["MSFT"]["status"] == "closed"
        assert by_sym["MSFT"]["current_shares"] == 0
        assert by_sym["MSFT"]["unrealized_pnl"] == 0.0
        assert by_sym["MSFT"]["realized_pnl"] < 0.0  # bought at 200, sold at 190
        # Sum of per-symbol net PnL equals total account PnL
        assert sum(r["net_pnl"] for r in by_sym.values()) == pytest.approx(
            bridge["total_pnl"], abs=0.05
        )

    def test_relative_benchmark_metrics_match_analytical_beta_alpha_ir_and_capture(self):
        dates = _trading_dates(date(2026, 1, 5), 31)
        # Alternating positive and negative daily benchmark returns (30 intervals)
        bm_rets = np.array([0.012 if i % 2 == 0 else -0.008 for i in range(30)], dtype=float)
        # Portfolio has exact beta = 1.5 plus constant daily alpha = +0.001
        port_rets = 1.5 * bm_rets + 0.001

        bm_closes = [100.0]
        port_equities = [100_000.0]
        for rb, rp in zip(bm_rets, port_rets, strict=True):
            bm_closes.append(bm_closes[-1] * (1.0 + rb))
            port_equities.append(port_equities[-1] * (1.0 + rp))

        nav_history = []
        peak = port_equities[0]
        for idx, (dt, eq) in enumerate(zip(dates, port_equities, strict=True)):
            peak = max(peak, eq)
            dd = (peak - eq) / peak if peak > 0 else 0.0
            nav_history.append(
                {
                    "as_of": dt,
                    "equity": round(eq, 4),
                    "cash": round(eq, 4),
                    "market_value": 0.0,
                    "drawdown": round(dd, 6),
                    "daily_return": None if idx == 0 else round(float(port_rets[idx - 1]), 6),
                    "positions_count": 0,
                    "turnover": 0.0,
                }
            )

        acct = PortfolioAccount(
            account_id="desk-alpha",
            name="Alpha Desk",
            market="us",
            initial_cash=100_000.0,
            cash=port_equities[-1],
            peak_equity=peak,
            kill_switch_active=False,
            positions={},
        )
        report = compute_paper_performance(
            account=acct,
            nav_history=nav_history,
            fills=[],
            orders=[],
            corporate_actions=[],
            benchmark_history={"symbol": "^GSPC", "dates": dates, "close": bm_closes},
            benchmark_ticker="^GSPC",
            benchmark_source="market_default",
            risk_free_rate_annual=0.0,
        )

        bm = report["benchmark_comparison"]
        assert bm["status"] == "ok"
        assert bm["overlap_observations"] == 30
        assert bm["periods_per_year"] == 252.0
        assert bm["sample_warning"] is None
        assert bm["beta"] == pytest.approx(1.5, abs=1e-3)
        assert bm["alpha_annualized"] == pytest.approx(0.001 * 252.0, abs=1e-3)
        assert bm["correlation"] == pytest.approx(1.0, abs=1e-4)
        assert bm["r_squared"] == pytest.approx(1.0, abs=1e-4)
        assert bm["tracking_error"] > 0.0
        assert bm["information_ratio"] > 0.0
        # On up days: rp = 1.5*0.012 + 0.001 = 0.019 vs rb = 0.012 -> upside capture = 0.019 / 0.012
        assert bm["upside_capture"] == pytest.approx(0.019 / 0.012, abs=1e-3)
        # On down days: rp = 1.5*(-0.008) + 0.001 = -0.011 vs rb = -0.008 -> downside capture = 1.375
        assert bm["downside_capture"] == pytest.approx(0.011 / 0.008, abs=1e-3)
        assert bm["capture_ratio"] == pytest.approx((0.019 / 0.012) / (0.011 / 0.008), abs=1e-2)
        # Portfolio beats benchmark on every up day (15/30) and lags on down days (0/15) -> 0.50
        assert bm["batting_average"] == pytest.approx(0.5, abs=1e-4)

        # Normalized benchmark curve anchors at portfolio's first overlap NAV (100,000)
        curve = report["equity_curve"]
        assert len(curve) == 31
        assert curve[0]["benchmark"] == pytest.approx(100_000.0, abs=1e-2)
        assert curve[0]["active_return"] == pytest.approx(0.0, abs=1e-6)
        assert curve[-1]["active_return"] == pytest.approx(bm["cumulative_active_return"], abs=1e-4)

    def test_zero_tracking_error_leaves_information_ratio_none(self):
        dates = _trading_dates(date(2026, 2, 2), 10)
        closes = [100.0 * (1.005**i) for i in range(10)]
        equities = [100_000.0 * (1.005**i) for i in range(10)]
        nav_history = [
            {
                "as_of": dt,
                "equity": eq,
                "cash": eq,
                "market_value": 0.0,
                "drawdown": 0.0,
                "daily_return": None if i == 0 else 0.005,
                "positions_count": 0,
                "turnover": 0.0,
            }
            for i, (dt, eq) in enumerate(zip(dates, equities, strict=True))
        ]
        acct = PortfolioAccount(
            account_id="idx",
            name="Index Mirror",
            market="us",
            initial_cash=100_000.0,
            cash=equities[-1],
            peak_equity=equities[-1],
            kill_switch_active=False,
            positions={},
        )
        report = compute_paper_performance(
            account=acct,
            nav_history=nav_history,
            fills=[],
            orders=[],
            corporate_actions=[],
            benchmark_history={"symbol": "^GSPC", "dates": dates, "close": closes},
            benchmark_ticker="^GSPC",
        )
        bm = report["benchmark_comparison"]
        assert bm["status"] == "ok"
        assert bm["tracking_error"] == 0.0
        assert bm["information_ratio"] is None

    def test_fresh_account_and_unavailable_benchmark_degrade_cleanly(self):
        acct = PortfolioAccount(
            account_id="new-desk",
            name="New Desk",
            market="us",
            initial_cash=50_000.0,
            cash=50_000.0,
            peak_equity=50_000.0,
            kill_switch_active=False,
            positions={},
        )
        report = compute_paper_performance(
            account=acct,
            nav_history=[],
            fills=[],
            orders=[],
            corporate_actions=[],
            benchmark_history=None,
            benchmark_ticker="^GSPC",
            benchmark_unavailable=True,
        )
        assert report["portfolio_metrics"]["observations"] == 0
        assert report["portfolio_metrics"]["total_return"] == 0.0
        assert report["portfolio_metrics"]["sharpe"] is None
        assert report["benchmark_comparison"]["status"] == "unavailable"
        assert report["benchmark_comparison"]["information_ratio"] is None
        assert report["pnl_bridge"]["reconciliation_residual"] == 0.0
        assert report["ledger_history"]["complete"] is True
        assert report["symbol_attribution"] == {
            "items": [],
            "total_symbols": 0,
            "omitted_symbols": 0,
        }

    def test_symbol_attribution_is_bounded_and_ranked_by_abs_net_pnl(self):
        acct = PortfolioAccount(
            account_id="cap-desk",
            name="Cap Desk",
            market="us",
            initial_cash=100_000.0,
            cash=101_400.0,
            peak_equity=101_400.0,
            kill_switch_active=False,
            positions={},
        )
        fills = [
            {
                "symbol": "AAA",
                "rebalance_id": "r1",
                "side": "sell",
                "gross_value": 10_000.0,
                "commission_and_tax": 10.0,
                "slippage_cost": 5.0,
                "impact_cost": 0.0,
                "realized_pnl": 500.0,
            },
            {
                "symbol": "BBB",
                "rebalance_id": "r1",
                "side": "sell",
                "gross_value": 10_000.0,
                "commission_and_tax": 10.0,
                "slippage_cost": 5.0,
                "impact_cost": 0.0,
                "realized_pnl": -1200.0,
            },
            {
                "symbol": "CCC",
                "rebalance_id": "r1",
                "side": "sell",
                "gross_value": 10_000.0,
                "commission_and_tax": 10.0,
                "slippage_cost": 5.0,
                "impact_cost": 0.0,
                "realized_pnl": 2000.0,
            },
            {
                "symbol": "DDD",
                "rebalance_id": "r1",
                "side": "sell",
                "gross_value": 10_000.0,
                "commission_and_tax": 10.0,
                "slippage_cost": 5.0,
                "impact_cost": 0.0,
                "realized_pnl": 100.0,
            },
        ]
        report = compute_paper_performance(
            account=acct,
            nav_history=[],
            fills=fills,
            orders=[],
            corporate_actions=[],
            top_symbols_limit=2,
        )
        attr = report["symbol_attribution"]
        assert attr["total_symbols"] == 4
        assert attr["omitted_symbols"] == 2
        assert [row["symbol"] for row in attr["items"]] == ["CCC", "BBB"]

    def test_weekly_mark_cadence_scales_annualization_factor(self):
        # 8 weekly NAV snapshots (7 calendar days apart)
        start = date(2026, 1, 2)
        dates = [(start + timedelta(days=7 * i)).isoformat() for i in range(8)]
        bm_closes = [100.0 * (1.01 if i % 2 == 0 else 0.995) ** (i + 1) for i in range(8)]
        port_eqs = [100_000.0 * (1.015 if i % 2 == 0 else 0.998) ** (i + 1) for i in range(8)]
        nav_history = [
            {
                "as_of": dt,
                "equity": eq,
                "cash": eq,
                "market_value": 0.0,
                "drawdown": 0.0,
                "daily_return": None if i == 0 else (port_eqs[i] / port_eqs[i - 1] - 1.0),
                "positions_count": 0,
                "turnover": 0.0,
            }
            for i, (dt, eq) in enumerate(zip(dates, port_eqs, strict=True))
        ]
        acct = PortfolioAccount(
            account_id="wk-desk",
            name="Weekly Desk",
            market="us",
            initial_cash=100_000.0,
            cash=port_eqs[-1],
            peak_equity=max(port_eqs),
            kill_switch_active=False,
            positions={},
        )
        report = compute_paper_performance(
            account=acct,
            nav_history=nav_history,
            fills=[],
            orders=[],
            corporate_actions=[],
            benchmark_history={"symbol": "^GSPC", "dates": dates, "close": bm_closes},
            benchmark_ticker="^GSPC",
        )
        bm = report["benchmark_comparison"]
        assert bm["status"] == "ok"
        assert bm["periods_per_year"] == pytest.approx(365.25 / 7.0, abs=0.5)
        assert bm["sample_warning"] is not None  # 7 intervals < 20 triggers low-sample notice

    def test_ledger_history_discloses_when_a_table_reaches_the_row_cap(self):
        acct = PortfolioAccount(
            account_id="cap-hist",
            name="Cap History",
            market="us",
            initial_cash=100_000.0,
            cash=100_000.0,
            peak_equity=100_000.0,
            kill_switch_active=False,
            positions={},
        )
        fill = {
            "symbol": "AAA",
            "rebalance_id": "r1",
            "side": "sell",
            "gross_value": 1_000.0,
            "commission_and_tax": 1.0,
            "slippage_cost": 0.5,
            "impact_cost": 0.0,
            "realized_pnl": 10.0,
        }

        # Ledger reads are newest-first with LIMIT: a table returning exactly the cap may
        # have dropped older rows, so the report must disclose it instead of staying silent.
        capped = compute_paper_performance(
            account=acct,
            nav_history=[],
            fills=[dict(fill) for _ in range(3)],
            orders=[],
            corporate_actions=[],
            history_rows_limit=3,
        )
        assert capped["ledger_history"] == {
            "rows_limit": 3,
            "complete": False,
            "truncated_tables": ["fills"],
        }

        below_cap = compute_paper_performance(
            account=acct,
            nav_history=[],
            fills=[dict(fill)],
            orders=[],
            corporate_actions=[],
            history_rows_limit=3,
        )
        assert below_cap["ledger_history"]["complete"] is True
        assert below_cap["ledger_history"]["truncated_tables"] == []

        uncapped = compute_paper_performance(
            account=acct, nav_history=[], fills=[dict(fill)], orders=[], corporate_actions=[]
        )
        assert uncapped["ledger_history"] == {
            "rows_limit": None,
            "complete": True,
            "truncated_tables": [],
        }
