from app.backtest.costs import CN_STOCK
from app.quant.backtest.engine import PortfolioBacktestConfig
from app.quant.execution.broker import PaperBroker
from app.quant.execution.ledger import PaperOMS, QuantLedger
from app.quant.execution.rebalancer import RebalanceConfig
from app.quant.execution.risk_gate import PreTradeRiskGate, PreTradeRiskLimits
from tests.unit.quant.test_paper_backtest_parity import PANEL, SCHEDULE
from tests.unit.quant.trade_rules_support import LOT, run_schedule


def assert_order_and_book_parity(engine, bar, ledger, prices, result, trades):
    expected = sorted((t["symbol"], t["action"], int(t["shares"])) for t in trades)
    assert sorted((o.symbol, o.side, o.shares) for o in result.planned_orders) == expected
    account = ledger.get_account("a")
    assert abs(account.cash - float(engine.cash_series.iloc[bar])) <= 0.01
    for symbol, weight in engine.weights_history.iloc[bar].items():
        expected_shares = round(weight * float(engine.equity_curve.iloc[bar]) / prices[symbol])
        actual = account.positions.get(symbol)
        assert (actual.shares if actual else 0) == expected_shares


def test_three_rebalances_match_orders_amounts_and_daily_equity(tmp_path):
    cash = 100000.0
    config = RebalanceConfig(lot_size=LOT, min_trade_notional=500, turnover_deadband=0.005,
                             cash_buffer_pct=0.01, fit_target_to_capital=True, fit_max_weight=0.25)
    engine, trades = run_schedule(PANEL, SCHEDULE, PortfolioBacktestConfig(
        initial_cash=cash, cost_model=CN_STOCK, lot_size=LOT, enforce_t_plus_1=True,
        enforce_price_limits=False, impact_coeff=0, max_adv_participation=None,
        turnover_deadband=0.005, min_trade_notional=500, cash_buffer_pct=0.01,
        fit_target_to_capital=True, fit_max_weight=0.25))
    ledger = QuantLedger(tmp_path / "parity.db")
    ledger.create_account("a", "Account", initial_cash=cash, market="cn")
    limits = PreTradeRiskLimits(max_single_order_pct=1, max_single_weight=1,
                               max_sector_weight=None, max_drawdown_kill_switch=1)
    oms = PaperOMS(ledger=ledger, broker=PaperBroker(cost_model=CN_STOCK),
                   risk_gate=PreTradeRiskGate(limits), rebalance_config=config)
    for bar in sorted(SCHEDULE):
        date = PANEL.dates[bar + 1].strftime("%Y-%m-%d")
        prices = {symbol: float(PANEL.open.iloc[bar + 1][symbol]) for symbol in PANEL.symbols}
        result = oms.rebalance_to_weights("a", SCHEDULE[bar], prices, rebalance_id=f"r{bar}", as_of=date)
        paper = sorted((f.symbol, f.side, f.shares, round(f.gross_value, 2)) for f in result.fills)
        backtest = sorted((t["symbol"], t["action"], int(t["shares"]), round(t["shares"] * t["price"], 2)) for t in trades[bar])
        assert paper == backtest
        assert_order_and_book_parity(engine, bar + 1, ledger, prices, result, trades[bar])
        assert abs(result.nav_snapshot.equity - float(engine.equity_curve.iloc[bar + 1])) <= 0.01
