"""Tests for deterministic target-weight rebalancer and SEC 15c3-5 pre-trade risk gate."""

from __future__ import annotations

import pandas as pd

from app.quant.execution.models import OrderRequest, PortfolioAccount, Position
from app.quant.execution.rebalancer import RebalanceConfig, plan_rebalance_orders
from app.quant.execution.risk_gate import PreTradeRiskGate, PreTradeRiskLimits


def _sample_account(
    *,
    cash: float = 50_000.0,
    positions: dict[str, Position] | None = None,
    peak_equity: float = 100_000.0,
    kill_switch_active: bool = False,
    market: str = "us",
) -> PortfolioAccount:
    return PortfolioAccount(
        account_id="acct-1",
        name="Test Paper",
        market=market,  # type: ignore[arg-type]
        initial_cash=100_000.0,
        cash=cash,
        peak_equity=peak_equity,
        kill_switch_active=kill_switch_active,
        positions=positions or {},
    )


class TestRebalancer:
    def test_generates_sells_before_buys_with_lot_rounding_deadband_and_idempotent_ids(self):
        acct = _sample_account(
            cash=10_000.0,
            positions={
                "AAPL": Position(symbol="AAPL", shares=500, avg_cost=100.0, last_price=100.0),
                "MSFT": Position(symbol="MSFT", shares=400, avg_cost=100.0, last_price=100.0),
            },
        )
        # Equity = 10k + 50k + 40k = 100k; current weights: AAPL=0.50, MSFT=0.40, NVDA=0.00
        # Target: AAPL=0.496 (within 0.01 deadband -> frozen!), MSFT=0.10 (sell), NVDA=0.35 (buy)
        target = pd.Series({"AAPL": 0.496, "MSFT": 0.10, "NVDA": 0.35})
        prices = {"AAPL": 100.0, "MSFT": 100.0, "NVDA": 100.0}

        orders = plan_rebalance_orders(
            acct,
            target,
            prices,
            rebalance_id="reb-2026-12-03",
            config=RebalanceConfig(
                lot_size=10,
                min_trade_notional=500.0,
                turnover_deadband=0.01,
                cash_buffer_pct=0.01,
                fit_target_to_capital=False,
            ),
        )

        # AAPL skipped by deadband; MSFT sell comes BEFORE NVDA buy
        assert [o.symbol for o in orders] == ["MSFT", "NVDA"]
        assert [o.side for o in orders] == ["sell", "buy"]
        assert all(o.shares % 10 == 0 for o in orders)
        assert orders[0].client_order_id == "reb-2026-12-03:sell:MSFT"
        assert orders[1].client_order_id == "reb-2026-12-03:buy:NVDA"

    def test_cn_lot_size_100_and_min_notional_filter_suppress_dust(self):
        acct = _sample_account(cash=100_000.0, market="cn")
        # 600000 at 10.0 RMB: target 0.30 -> 30,000 RMB -> 3,000 shares (30 lots)
        # 600519 at 1,500 RMB: target 0.005 -> 500 RMB -> 0 lots (< 100 shares = 150,000 RMB) -> skipped
        target = pd.Series({"600000": 0.30, "600519": 0.005})
        prices = {"600000": 10.0, "600519": 1500.0}

        orders = plan_rebalance_orders(
            acct,
            target,
            prices,
            rebalance_id="cn-reb-1",
            config=RebalanceConfig(
                lot_size=100,
                min_trade_notional=1000.0,
                turnover_deadband=0.0,
                fit_target_to_capital=False,
            ),
        )
        assert len(orders) == 1
        assert orders[0].symbol == "600000"
        assert orders[0].shares == 3000

    def test_deadband_neither_holds_back_an_entry_nor_keeps_an_exit(self):
        # Equity = 99,300 + 400 + 300 = 100k. HELD is at 0.40% and stays in the
        # target at 0.41%: a resize below the band, so it is not traded. ENTER
        # and EXIT sit below the band too, but one joins the target and the
        # other leaves it, so both are traded. The dust filter is switched off
        # here so that it cannot answer for the band; it is tested on its own.
        acct = _sample_account(
            cash=99_300.0,
            positions={
                "HELD": Position(symbol="HELD", shares=4, avg_cost=100.0, last_price=100.0),
                "EXIT": Position(symbol="EXIT", shares=3, avg_cost=100.0, last_price=100.0),
            },
        )
        target = pd.Series({"HELD": 0.0041, "ENTER": 0.0020, "EXIT": 0.0})
        prices = {"HELD": 100.0, "ENTER": 100.0, "EXIT": 100.0}

        orders = plan_rebalance_orders(
            acct,
            target,
            prices,
            rebalance_id="broad-1",
            config=RebalanceConfig(
                lot_size=1,
                min_trade_notional=0.0,
                turnover_deadband=0.005,
                fit_target_to_capital=False,
            ),
        )

        assert [(o.side, o.symbol, o.shares) for o in orders] == [
            ("sell", "EXIT", 3),
            ("buy", "ENTER", 2),
        ]


class TestPreTradeRiskGate:
    def test_kill_switch_and_drawdown_block_buys_but_allow_risk_reducing_sells(self):
        # Peak=100k, current equity = 20k cash + 55k AAPL = 75k -> 25% drawdown (> 20% kill switch)
        acct = _sample_account(
            cash=20_000.0,
            peak_equity=100_000.0,
            positions={
                "AAPL": Position(symbol="AAPL", shares=550, avg_cost=120.0, last_price=100.0)
            },
        )
        prices = {"AAPL": 100.0, "MSFT": 100.0}
        orders = [
            OrderRequest(
                client_order_id="r1:sell:AAPL",
                rebalance_id="r1",
                account_id="acct-1",
                symbol="AAPL",
                side="sell",
                shares=200,
                reference_price=100.0,
                estimated_notional=20_000.0,
            ),
            OrderRequest(
                client_order_id="r1:buy:MSFT",
                rebalance_id="r1",
                account_id="acct-1",
                symbol="MSFT",
                side="buy",
                shares=100,
                reference_price=100.0,
                estimated_notional=10_000.0,
            ),
        ]
        gate = PreTradeRiskGate(PreTradeRiskLimits(max_drawdown_kill_switch=0.20))
        approved, results = gate.evaluate_slate(acct, orders, prices=prices)

        assert [o.symbol for o in approved] == ["AAPL"]
        msft_check = next(r for r in results if r.order.symbol == "MSFT")
        assert not msft_check.approved
        assert any("drawdown_kill_switch" in v for v in msft_check.violations)

    def test_enforces_single_name_sector_adv_restricted_duplicate_and_t_plus_1(self):
        acct = _sample_account(
            cash=80_000.0,
            market="cn",
            positions={
                "600000": Position(
                    symbol="600000", shares=2000, avg_cost=10.0, bought_today=2000, last_price=10.0
                ),
            },
        )
        # Equity = 100k
        prices = {"600000": 10.0, "600036": 10.0, "000001": 10.0, "BAD": 10.0, "ILLIQ": 10.0}
        sectors = {"600000": "Bank", "600036": "Bank", "000001": "Bank", "ILLIQ": "Tech"}
        adv = {"600000": 500_000.0, "600036": 500_000.0, "000001": 500_000.0, "ILLIQ": 50_000.0}

        orders = [
            # 1) T+1 violation: bought 2000 shares today, trying to sell 1000 today
            OrderRequest("id-t1", "r2", "acct-1", "600000", "sell", 1000, 10.0, 10_000.0),
            # 2) Restricted list violation
            OrderRequest("id-res", "r2", "acct-1", "BAD", "buy", 500, 10.0, 5_000.0),
            # 3) Duplicate client_order_id
            OrderRequest("dup-id", "r2", "acct-1", "600036", "buy", 500, 10.0, 5_000.0),
            # 4) ADV participation violation (10k > 10% of 50k ADV = 5k)
            OrderRequest("id-adv", "r2", "acct-1", "ILLIQ", "buy", 1000, 10.0, 10_000.0),
            # 5) Valid Bank buy: 15k -> Bank goes 20k + 15k = 35k <= 40k sector cap
            OrderRequest("id-ok", "r2", "acct-1", "600036", "buy", 1500, 10.0, 15_000.0),
            # 6) Cumulative sector breach: another 10k Bank -> 45k > 40k sector cap!
            OrderRequest("id-sec", "r2", "acct-1", "000001", "buy", 1000, 10.0, 10_000.0),
        ]

        gate = PreTradeRiskGate(
            PreTradeRiskLimits(
                max_single_order_pct=0.25,
                max_single_weight=0.25,
                max_sector_weight=0.40,
                max_adv_participation=0.10,
                restricted_symbols=frozenset({"BAD"}),
                enforce_t_plus_1=True,
            )
        )
        approved, results = gate.evaluate_slate(
            acct,
            orders,
            prices=prices,
            sectors=sectors,
            adv_notional=adv,
            existing_client_order_ids=frozenset({"dup-id"}),
        )

        assert [o.client_order_id for o in approved] == ["id-ok"]
        by_id = {r.order.client_order_id: r.violations for r in results}
        assert any("t_plus_1" in v for v in by_id["id-t1"])
        assert any("restricted_symbol" in v for v in by_id["id-res"])
        assert any("duplicate_client_order_id" in v for v in by_id["dup-id"])
        assert any("adv_participation" in v for v in by_id["id-adv"])
        assert any("max_sector_weight" in v for v in by_id["id-sec"])

    def test_price_collar_blocks_fat_finger_price(self):
        acct = _sample_account(
            cash=50_000.0,
            positions={"AAPL": Position("AAPL", 500, 100.0, last_price=100.0)},
        )
        # Fat-finger price 140 vs last_price 100 (+40% > 10% collar)
        bad_order = OrderRequest("ff-1", "r3", "acct-1", "AAPL", "buy", 100, 140.0, 14_000.0)
        gate = PreTradeRiskGate(PreTradeRiskLimits(price_collar_pct=0.10))
        approved, results = gate.evaluate_slate(acct, [bad_order], prices={"AAPL": 140.0})
        assert approved == []
        assert any("price_collar" in v for v in results[0].violations)
