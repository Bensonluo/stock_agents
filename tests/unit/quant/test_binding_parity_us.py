import pandas as pd
import pytest

from app.backtest.costs import US_STOCK
from app.quant.backtest.engine import PortfolioBacktestConfig
from app.quant.data.panel import MarketPanel
from app.quant.execution.broker import PaperBroker
from app.quant.execution.ledger import PaperOMS, QuantLedger
from app.quant.execution.rebalancer import RebalanceConfig
from app.quant.execution.risk_gate import PreTradeRiskGate, PreTradeRiskLimits
from tests.unit.quant.test_binding_parity import assert_order_and_book_parity
from tests.unit.quant.trade_rules_support import run_schedule


def us_panel(prices):
    dates = pd.bdate_range("2025-01-02", periods=len(next(iter(prices.values()))))
    frames = {
        symbol: pd.DataFrame(
            {"open": path, "high": path, "low": path, "close": path, "volume": 1_000_000},
            index=dates,
        )
        for symbol, path in prices.items()
    }
    return MarketPanel.from_symbol_frames(frames, market="us")


PANEL_US = us_panel({
    "AAA": [100, 101, 105, 103, 104],
    "BBB": [50, 51, 49, 52, 51],
    "CCC": [25, 26, 27, 28, 29],
})


def compare_books(tmp_path, panel, schedule, cash=100_000, **rules):
    rules = {"turnover_deadband": 0.005, "min_trade_notional": 500,
             "cash_buffer_pct": 0.01, "fit_target_to_capital": True,
             "fit_max_weight": 0.25, **rules}
    engine, trades = run_schedule(panel, schedule, PortfolioBacktestConfig(
        initial_cash=cash, cost_model=US_STOCK, impact_coeff=0,
        max_adv_participation=None, **rules))
    ledger = QuantLedger(tmp_path / "us-parity.db")
    ledger.create_account("a", "Account", initial_cash=cash, market="us")
    limits = PreTradeRiskLimits(max_single_order_pct=1, max_single_weight=1,
                               max_sector_weight=None, max_drawdown_kill_switch=1)
    oms = PaperOMS(ledger=ledger, broker=PaperBroker(cost_model=US_STOCK),
                   risk_gate=PreTradeRiskGate(limits),
                   rebalance_config=RebalanceConfig(lot_size=None, **rules))
    results = []
    for bar in range(1, len(panel.dates)):
        date = panel.dates[bar].strftime("%Y-%m-%d")
        prices = {symbol: float(panel.open.iloc[bar][symbol]) for symbol in panel.symbols}
        if bar - 1 in schedule:
            result = oms.rebalance_to_weights("a", schedule[bar - 1], prices,
                                              rebalance_id=f"r{bar}", as_of=date)
            paper = sorted((f.symbol, f.side, f.shares, round(f.gross_value, 2)) for f in result.fills)
            backtest = sorted((t["symbol"], t["action"], int(t["shares"]),
                               round(t["shares"] * t["price"], 2)) for t in trades[bar - 1])
            assert paper == backtest
            assert_order_and_book_parity(engine, bar, ledger, prices, result, trades[bar - 1])
            assert not result.rejected
            equity = result.nav_snapshot.equity
            results.append((result, trades[bar - 1]))
        else:
            equity = oms.mark_to_market("a", prices, as_of=date).equity
        assert equity == pytest.approx(float(engine.equity_curve.iloc[bar]), abs=0.01)
    return results


def test_us_three_rebalances_match_fills_and_daily_equity(tmp_path):
    schedule = {0: {"AAA": 0.2, "BBB": 0.2, "CCC": 0.2},
                1: {"AAA": 0.1, "BBB": 0.25, "CCC": 0.2},
                2: {"AAA": 0.24, "BBB": 0.1, "CCC": 0.2}}
    results = compare_books(tmp_path, PANEL_US, schedule)
    assert all(result.fills for result, _ in results)


def test_us_small_capital_keeps_unaffordable_names_in_cash(tmp_path):
    panel = us_panel({"AAA": [20, 20], "BBB": [30, 30], "CCC": [300, 300]})
    results = compare_books(tmp_path, panel, {0: {"AAA": 0.2, "BBB": 0.2, "CCC": 0.2}},
                            cash=400, min_trade_notional=0, cash_buffer_pct=0)
    result, _ = results[0]
    assert {f.symbol for f in result.fills} == {"AAA", "BBB"}
    assert all(isinstance(f.shares, int) for f in result.fills)
    assert result.nav_snapshot.cash > 0


def test_us_costs_match_on_same_slate(tmp_path):
    results = compare_books(tmp_path, PANEL_US, {0: {"AAA": 0.2, "BBB": 0.2}})
    result, trades = results[0]
    assert result.fills
    for fill in result.fills:
        trade = next(row for row in trades if row["symbol"] == fill.symbol)
        assert fill.commission_and_tax == pytest.approx(trade["commission_and_tax"], abs=0.0001)
        assert fill.slippage_cost == pytest.approx(trade["slippage_cost"], abs=0.0001)
        assert fill.commission_and_tax == pytest.approx(fill.gross_value * 0.001, abs=0.0001)
        assert fill.slippage_cost == pytest.approx(fill.shares * 0.0005 * float(PANEL_US.open.iloc[1][fill.symbol]), abs=0.0001)


def test_us_capital_fit_caps_target_weight(tmp_path):
    results = compare_books(tmp_path, PANEL_US, {0: {"AAA": 0.8, "BBB": 0.1}})
    result, _ = results[0]
    fill = next(fill for fill in result.fills if fill.symbol == "AAA")
    assert fill.shares * float(PANEL_US.open.iloc[1]["AAA"]) <= 25_000
    assert fill.shares > 0
