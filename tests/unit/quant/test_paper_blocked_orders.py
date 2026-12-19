"""The orders the minimum trade amount holds back at one paper rebalance.

``test_paper_lot_fit_disclosure.py`` covers the reading of the target: the names a
book built from cash could not open under the minimum. This is about the slate: the
orders the planner drew for names the account already holds and then laid aside
because they were worth less than the minimum. The reading does not count those, and
before this the planner kept no record of them either.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime

import pytest
from fastapi.testclient import TestClient

from app.api.routes.quant import get_quant_ledger
from app.main import app
from app.quant.data.panel import MarketKind
from app.quant.execution import daily_cycle
from app.quant.execution.daily_cycle import run_paper_daily_cycle
from app.quant.execution.ledger import MAX_LISTED_BLOCKED_ORDERS, PaperOMS, QuantLedger
from app.quant.execution.mandate import PaperMandate
from app.quant.execution.models import BlockedOrder, PortfolioAccount, Position
from app.quant.execution.rebalancer import RebalanceConfig, plan_rebalance

# 600000 trades at 3.0, so a lot of 100 shares is worth 300: under the desk's
# minimum of 500, whatever the account holds.
PRICE = 3.0
MINIMUM = 500.0
# No deadband, so that the minimum is the one rule that can keep an order back.
PLAIN = {"turnover_deadband": 0.0}

# Two days in a row, for a mandate that rebalances daily.
DUE_DAY = "2026-12-01"
NEXT_DAY = "2026-12-02"

_DAILY = PaperMandate(
    universe="us_core_leaders",
    strategies=("cross_sectional",),
    rebalance_freq="daily",
    turnover_deadband=0.0,
    fit_target_to_capital=False,
)

_MONTHLY = PaperMandate(
    universe="us_core_leaders",
    strategies=("cross_sectional", "defensive"),
    rebalance_freq="monthly",
)


def _account(
    *, cash: float, market: MarketKind = "cn", positions: dict[str, Position] | None = None
) -> PortfolioAccount:
    return PortfolioAccount(
        account_id="desk-1",
        name="Desk",
        market=market,
        initial_cash=100_000.0,
        cash=cash,
        peak_equity=100_000.0,
        positions=positions or {},
    )


def _holding(shares: int) -> PortfolioAccount:
    """An account of 100,000 that holds ``shares`` of 600000 at 3.0."""
    return _account(
        cash=100_000.0 - shares * PRICE,
        positions={
            "600000": Position(symbol="600000", shares=shares, avg_cost=PRICE, last_price=PRICE)
        },
    )


def _plan(account: PortfolioAccount, target: dict, prices: dict, **config):
    """Plan on the target as written, so that the minimum is the rule under test."""
    return plan_rebalance(
        account,
        target,
        prices,
        rebalance_id="reb-1",
        config=RebalanceConfig(fit_target_to_capital=False, **config),
    )


def _desk(ledger: QuantLedger, **config) -> PaperOMS:
    return PaperOMS(
        ledger=ledger,
        rebalance_config=RebalanceConfig(fit_target_to_capital=False, **PLAIN, **config),
    )


def _row(symbol: str, side: str, shares: int, notional: float) -> dict:
    return {
        "symbol": symbol,
        "side": side,
        "shares": shares,
        "notional": notional,
        "reason": "min_trade_notional",
    }


class TestRebalancePlan:
    def test_a_trim_worth_less_than_the_minimum_is_listed_with_the_rule_that_held_it(self):
        # 1,000 shares held and the target asks for 900: the 100 shares off are
        # worth 300. The lot-fit reading counts no name here; the position is held.
        plan = _plan(_holding(1000), {"600000": 0.027}, {"600000": PRICE}, lot_size=100, **PLAIN)

        assert plan.orders == []
        assert plan.blocked_orders == [
            BlockedOrder(
                symbol="600000",
                side="sell",
                shares=100,
                notional=300.0,
                reason="min_trade_notional",
            )
        ]

    def test_a_buy_worth_less_than_the_minimum_is_listed(self):
        # 450 buys 150 shares, a whole number of them at a lot size of one.
        plan = _plan(
            _account(cash=100_000.0), {"600000": 0.0045}, {"600000": PRICE}, lot_size=1, **PLAIN
        )

        assert plan.orders == []
        assert [(row.side, row.shares, row.notional) for row in plan.blocked_orders] == [
            ("buy", 150, 450.0)
        ]

    def test_a_sale_that_closes_the_position_is_placed_and_not_listed(self):
        # A lot no target asks for is sold whatever it is worth.
        plan = _plan(_holding(100), {"600000": 0.0}, {"600000": PRICE}, lot_size=100, **PLAIN)

        assert [(order.side, order.symbol, order.shares) for order in plan.orders] == [
            ("sell", "600000", 100)
        ]
        assert plan.blocked_orders == []

    def test_nothing_is_listed_without_a_minimum(self):
        plan = _plan(
            _holding(1000),
            {"600000": 0.027},
            {"600000": PRICE},
            lot_size=100,
            min_trade_notional=0.0,
            **PLAIN,
        )

        assert [(order.side, order.shares) for order in plan.orders] == [("sell", 100)]
        assert plan.blocked_orders == []

    def test_a_trim_smaller_than_one_lot_is_not_listed_as_held_back(self):
        # An odd lot of 950 shares, and a target that asks for 900: 50 shares come
        # off, less than one lot trades, which is the lot rule and not the minimum.
        plan = _plan(_holding(950), {"600000": 0.027}, {"600000": PRICE}, lot_size=100, **PLAIN)

        assert plan.orders == []
        assert plan.blocked_orders == []

    def test_an_account_without_equity_lists_nothing(self):
        plan = _plan(_account(cash=0.0), {"600000": 0.5}, {"600000": PRICE}, lot_size=100, **PLAIN)

        assert plan.orders == []
        assert plan.blocked_orders == []

    def test_orders_are_listed_in_the_order_the_slate_was_written(self):
        # Two names, both held at 1,000 shares and both asked for 100 fewer.
        account = _account(
            cash=100_000.0 - 6_000.0,
            positions={
                symbol: Position(symbol=symbol, shares=1000, avg_cost=PRICE, last_price=PRICE)
                for symbol in ("600036", "600000")
            },
        )
        target = {"600036": 0.027, "600000": 0.027}

        plan = _plan(account, target, {"600000": PRICE, "600036": PRICE}, lot_size=100, **PLAIN)

        assert [row.symbol for row in plan.blocked_orders] == ["600000", "600036"]


class TestExecutionReport:
    def test_report_states_the_orders_the_minimum_held_back(self, tmp_path):
        ledger = QuantLedger(db_path=tmp_path / "oms.db")
        ledger.create_account("desk-1", "Desk", initial_cash=100_000.0, market="cn")
        oms = _desk(ledger)

        # 300 shares at 3.0, then a target that asks for 200: the 100 shares off
        # are worth 300.
        oms.rebalance_to_weights(
            "desk-1", {"600000": 0.009}, {"600000": PRICE}, rebalance_id="reb-1", as_of="2026-12-03"
        )
        report = oms.rebalance_to_weights(
            "desk-1",
            {"600000": 0.0065},
            {"600000": PRICE},
            rebalance_id="reb-2",
            as_of="2026-12-04",
        )

        assert report.fills == []
        assert report.blocked_orders_reading() == {
            "min_trade_notional": MINIMUM,
            "total": 1,
            "notional": 300.0,
            "orders": [_row("600000", "sell", 100, 300.0)],
        }

    def test_reading_is_null_when_the_minimum_held_nothing_back(self, tmp_path):
        ledger = QuantLedger(db_path=tmp_path / "oms.db")
        ledger.create_account("desk-1", "Desk", initial_cash=100_000.0, market="cn")

        report = _desk(ledger).rebalance_to_weights(
            "desk-1", {"600000": 0.009}, {"600000": PRICE}, rebalance_id="reb-1", as_of="2026-12-03"
        )

        assert len(report.fills) == 1
        assert report.blocked_orders_reading() is None

    def test_reading_states_the_minimum_the_desk_was_built_with(self, tmp_path):
        # A desk that asks for 1,000 holds back the 300 shares that 900 would buy.
        ledger = QuantLedger(db_path=tmp_path / "oms.db")
        ledger.create_account("desk-1", "Desk", initial_cash=100_000.0, market="cn")

        report = _desk(ledger, min_trade_notional=1_000.0).rebalance_to_weights(
            "desk-1", {"600000": 0.009}, {"600000": PRICE}, rebalance_id="reb-1", as_of="2026-12-03"
        )

        assert report.fills == []
        assert report.blocked_orders_reading() == {
            "min_trade_notional": 1_000.0,
            "total": 1,
            "notional": 900.0,
            "orders": [_row("600000", "buy", 300, 900.0)],
        }

    def test_reading_lists_the_largest_orders_and_counts_them_all(self, tmp_path):
        # 25 names held, each trimmed by 100 shares: 24 at 3.0 and one at 4.0, whose
        # trim is the largest. The reading lists the largest first and says how
        # many there were.
        ledger = QuantLedger(db_path=tmp_path / "oms.db")
        ledger.create_account("desk-1", "Desk", initial_cash=100_000.0, market="cn")
        names = [f"{600000 + index}" for index in range(25)]
        prices = {name: PRICE for name in names}
        prices["600009"] = 4.0
        # 300 shares of each, then a target that asks for 200.
        first = {name: 0.009 for name in names}
        first["600009"] = 0.012
        second = {name: 0.0065 for name in names}
        second["600009"] = 0.0085

        _desk(ledger, min_trade_notional=0.0).rebalance_to_weights(
            "desk-1", first, prices, rebalance_id="reb-1", as_of="2026-12-03"
        )
        report = _desk(ledger).rebalance_to_weights(
            "desk-1", second, prices, rebalance_id="reb-2", as_of="2026-12-04"
        )

        reading = report.blocked_orders_reading()
        assert reading["total"] == 25
        assert reading["notional"] == pytest.approx(24 * 300.0 + 400.0)
        assert reading["orders"][0] == _row("600009", "sell", 100, 400.0)
        assert [row["symbol"] for row in reading["orders"][1:]] == [
            name for name in names if name != "600009"
        ][:19]
        assert len(reading["orders"]) == MAX_LISTED_BLOCKED_ORDERS


class TestRebalanceEndpoint:
    @pytest.fixture()
    def client(self, tmp_path):
        """HTTP client over a fresh ledger. An explicit rebalance loads no market panel."""
        ledger = QuantLedger(db_path=tmp_path / "rebalance_api.db")
        app.dependency_overrides[get_quant_ledger] = lambda: ledger
        try:
            with TestClient(app) as test_client:
                yield test_client
        finally:
            app.dependency_overrides.pop(get_quant_ledger, None)

    @staticmethod
    def _rebalance(client: TestClient, rebalance_id: str, target: dict) -> dict:
        response = client.post(
            "/api/quant/oms/accounts/desk-1/rebalance",
            json={
                "rebalance_id": rebalance_id,
                "as_of": "2026-12-04",
                "target_weights": target,
                "prices": {"600000": PRICE},
                "turnover_deadband": 0.0,
                "fit_target_to_capital": False,
            },
        )
        assert response.status_code == 200
        return response.json()

    def test_response_states_the_orders_the_minimum_held_back(self, client):
        created = client.post(
            "/api/quant/oms/accounts",
            json={"account_id": "desk-1", "name": "Desk", "initial_cash": 100_000, "market": "cn"},
        )
        assert created.status_code == 200
        self._rebalance(client, "reb-1", {"600000": 0.009})

        body = self._rebalance(client, "reb-2", {"600000": 0.0065})

        assert body["fills"] == []
        assert body["rejected"] == []
        assert body["blocked_orders"] == {
            "min_trade_notional": MINIMUM,
            "total": 1,
            "notional": 300.0,
            "orders": [_row("600000", "sell", 100, 300.0)],
        }

    def test_response_states_none_when_the_minimum_held_nothing_back(self, client):
        created = client.post(
            "/api/quant/oms/accounts",
            json={"account_id": "desk-1", "name": "Desk", "initial_cash": 100_000, "market": "cn"},
        )
        assert created.status_code == 200

        body = self._rebalance(client, "reb-1", {"600000": 0.009})

        assert len(body["fills"]) == 1
        assert body["blocked_orders"] is None


class TestDailyCycle:
    @staticmethod
    async def _no_marks(symbols, **kwargs):
        return {}

    @staticmethod
    async def _no_actions(symbols, **kwargs):
        return {}

    @pytest.mark.asyncio
    async def test_cycle_report_states_the_orders_the_minimum_held_back(
        self, tmp_path, make_panel, monkeypatch
    ):
        """Two cycles a day apart: the first opens a position, the second trims it.

        The signal is swapped for one that asks for 50 shares of AAPL and then for
        two fewer, so the trim is worth less than the minimum whatever the price.
        """
        ledger = QuantLedger(db_path=tmp_path / "cycle.db")
        ledger.create_account("desk-1", "Desk", initial_cash=200_000.0, market="us")
        ledger.set_mandate("desk-1", _DAILY)
        served: dict[str, object] = {}

        async def _load(**kwargs):
            served["panel"] = panel
            return panel, {"universe": kwargs.get("universe"), "bars": panel.n_bars}

        def _signal(signal_panel, **kwargs):
            # Priced at the open the desk trades at, the execution day's, which the
            # signal panel stops one bar short of.
            prices = {symbol: float(px) for symbol, px in served["panel"].open.iloc[-1].items()}
            account = ledger.get_account("desk-1")
            held = account.positions["AAPL"].shares if "AAPL" in account.positions else 0
            shares = 50 if held == 0 else held - 2
            weight = (shares + 0.25) * prices["AAPL"] / account.equity_at_prices(prices)
            return {"AAPL": weight}, {}, {}, {}, {}

        monkeypatch.setattr(daily_cycle, "compute_live_target_weights", _signal)
        for day in (DUE_DAY, NEXT_DAY):
            panel = make_panel(end=day)
            result = await run_paper_daily_cycle(
                ledger=ledger,
                loader=_load,
                marks_fetcher=self._no_marks,
                actions_fetcher=self._no_actions,
                now=datetime.fromisoformat(f"{day}T16:00:00"),
            )

        [report] = result["accounts"]
        assert report["status"] == "rebalanced"
        assert report["fills"] == 0
        [order] = report["blocked_orders"]["orders"]
        assert order["symbol"] == "AAPL"
        assert order["side"] == "sell"
        assert order["shares"] == 2
        assert order["reason"] == "min_trade_notional"
        assert report["blocked_orders"]["total"] == 1
        assert report["blocked_orders"]["min_trade_notional"] == MINIMUM
        assert report["blocked_orders"]["notional"] == order["notional"]

    @pytest.mark.asyncio
    async def test_the_cycle_hands_the_mandates_selection_buffer_to_the_signal(
        self, tmp_path, make_panel, monkeypatch
    ):
        ledger = QuantLedger(db_path=tmp_path / "cycle.db")
        ledger.create_account("desk-1", "Desk", initial_cash=200_000.0, market="us")
        ledger.set_mandate("desk-1", replace(_DAILY, selection_buffer=0.5))
        panel = make_panel(end=DUE_DAY)
        asked: list[dict[str, object]] = []

        async def _load(**kwargs):
            return panel, {"universe": kwargs.get("universe"), "bars": panel.n_bars}

        def _signal(signal_panel, **kwargs):
            asked.append(kwargs)
            return {}, {}, {}, {}, {}

        monkeypatch.setattr(daily_cycle, "compute_live_target_weights", _signal)
        await run_paper_daily_cycle(
            ledger=ledger,
            loader=_load,
            marks_fetcher=self._no_marks,
            actions_fetcher=self._no_actions,
            now=datetime.fromisoformat(f"{DUE_DAY}T16:00:00"),
        )

        assert [call.get("selection_buffer") for call in asked] == [0.5]

    @pytest.mark.asyncio
    async def test_cycle_that_only_marks_the_account_states_no_orders(self, tmp_path, make_panel):
        # A monthly mandate whose book is already built never trades on this day,
        # so the cycle only marks.
        panel = make_panel(end=NEXT_DAY)
        ledger = QuantLedger(db_path=tmp_path / "cycle.db")
        ledger.create_account("desk-1", "Desk", initial_cash=200_000.0, market="us")
        ledger.set_mandate("desk-1", _MONTHLY)
        ledger.clear_pending_build("desk-1", _MONTHLY)

        result = await run_paper_daily_cycle(
            ledger=ledger,
            loader=self._load(panel),
            marks_fetcher=self._no_marks,
            actions_fetcher=self._no_actions,
            now=datetime.fromisoformat(f"{NEXT_DAY}T16:00:00"),
        )

        [report] = result["accounts"]
        assert report["status"] == "marked"
        assert "blocked_orders" not in report

    @staticmethod
    def _load(panel):
        async def _serve(**kwargs):
            return panel, {"universe": kwargs.get("universe"), "bars": panel.n_bars}

        return _serve
