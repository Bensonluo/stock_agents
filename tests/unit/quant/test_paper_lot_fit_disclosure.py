"""The lot-fit reading on one paper rebalance: what whole lots kept out of the book.

The reading itself is measured by ``app/quant/portfolio/lot_fit.py`` and covered in
``test_lot_fit_disclosure.py``. These tests are about where the paper OMS takes it:
on the target the order slate was planned from, and what reaches the wire.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime

import pytest
from fastapi.testclient import TestClient

from app.api.routes.quant import get_quant_ledger
from app.main import app
from app.quant.data.panel import MarketKind
from app.quant.execution.daily_cycle import run_paper_daily_cycle
from app.quant.execution.ledger import PaperOMS, QuantLedger
from app.quant.execution.mandate import PaperMandate
from app.quant.execution.models import PortfolioAccount, Position
from app.quant.execution.rebalancer import RebalanceConfig, plan_rebalance, plan_rebalance_orders
from app.quant.portfolio.lot_fit import FIT_SHARE, LotFit, lot_fit_block

# 2026-12-01 (Tue) follows 2026-11-30 (Mon, last November bar): a monthly execution day.
DUE_DAY = "2026-12-01"
# 2026-12-02 (Wed) follows 2026-12-01: no monthly execution.
QUIET_DAY = "2026-12-02"

_MANDATE = PaperMandate(
    universe="us_core_leaders",
    strategies=("cross_sectional", "defensive"),
    rebalance_freq="monthly",
)
# 600000 trades at 10, so a lot of 100 shares costs 1,000; 600519 trades at 1,500,
# so its lot costs 150,000.
_WIDE = {"600000": 0.20, "600519": 0.005}
_PRICES = {"600000": 10.0, "600519": 1500.0}
_TRADE_EVERYTHING = {"min_trade_notional": 0.0, "turnover_deadband": 0.0}


def _account(
    *, cash: float, market: MarketKind = "cn", positions: dict[str, Position] | None = None
) -> PortfolioAccount:
    return PortfolioAccount(
        account_id="desk-1",
        name="Desk",
        market=market,
        initial_cash=cash,
        cash=cash,
        peak_equity=cash,
        positions=positions or {},
    )


def _plan(account: PortfolioAccount, target: dict, prices: dict, **config: float | int | None):
    """Plan on the target as written, so that the reading is the lot rule's alone."""
    return plan_rebalance(
        account,
        target,
        prices,
        rebalance_id="reb-1",
        config=RebalanceConfig(fit_target_to_capital=False, **config),
    )


def _loader(panel):
    """Fake universe loader that always serves ``panel``."""

    async def _load(**kwargs):
        return panel, {
            "universe": kwargs.get("universe"),
            "market": panel.market,
            "bars": panel.n_bars,
        }

    return _load


async def _no_marks(symbols, **kwargs):
    return {}


async def _no_actions(symbols, **kwargs):
    return {}


class TestRebalancePlan:
    def test_reading_counts_the_target_names_below_one_lot_and_their_weight(self):
        # 600000 asks for 20,000 and buys 2,000 shares. 600519 asks for 500, which is
        # less than one lot: it gets no order, approved or rejected, and its weight
        # stays in cash. The reading is the only place that says so.
        plan = _plan(_account(cash=100_000.0), _WIDE, _PRICES, lot_size=100, **_TRADE_EVERYTHING)

        assert [(order.side, order.symbol, order.shares) for order in plan.orders] == [
            ("buy", "600000", 2000)
        ]
        assert plan.lot_size == 100
        assert plan.equity == 100_000.0
        assert plan.lot_fit is not None
        assert plan.lot_fit.target_names == 2
        assert plan.lot_fit.below_lot_names == 1
        assert plan.lot_fit.below_lot_weight == pytest.approx(0.005)
        assert plan.lot_fit.target_gross == pytest.approx(0.205)
        assert plan.lot_fit.capital_full_fit == pytest.approx(30_000_000.0)
        assert plan.lot_fit.capital_fit_share == pytest.approx(5_000.0)

    def test_reading_measures_the_target_after_the_cash_buffer(self):
        # The target sums to 100% and is cut to 99%. One lot of TINY costs exactly the
        # 10% it asks for, so it is affordable as asked for and below one lot as planned.
        plan = _plan(
            _account(cash=100_000.0, market="us"),
            {"A": 0.90, "TINY": 0.10},
            {"A": 10.0, "TINY": 100.0},
            lot_size=100,
            **_TRADE_EVERYTHING,
        )

        assert [(order.symbol, order.shares) for order in plan.orders] == [("A", 8900)]
        assert plan.lot_fit is not None
        assert plan.lot_fit.target_gross == pytest.approx(0.99)
        assert plan.lot_fit.below_lot_names == 1
        assert plan.lot_fit.below_lot_weight == pytest.approx(0.099)

    def test_reading_measures_the_target_after_the_deadband(self):
        # HELD is worth 6% of the book and the band is 5%, so it keeps its weight
        # although the target asks for 2%. A lot costs 3% of the book: at the weight
        # it keeps the name is affordable, at the weight it is asked for it is not.
        held = Position(symbol="HELD", shares=200, avg_cost=300.0, last_price=300.0)
        account = _account(cash=940_000.0, positions={"HELD": held})
        target, prices = {"HELD": 0.02}, {"HELD": 300.0}

        kept = _plan(
            account, target, prices, lot_size=100, turnover_deadband=0.05, min_trade_notional=0.0
        )
        traded = _plan(account, target, prices, lot_size=100, **_TRADE_EVERYTHING)

        assert kept.orders == []
        assert kept.lot_fit is not None
        assert kept.lot_fit.target_gross == pytest.approx(0.06)
        assert kept.lot_fit.below_lot_names == 0
        assert [(order.side, order.shares) for order in traded.orders] == [("sell", 200)]
        assert traded.lot_fit is not None
        assert traded.lot_fit.below_lot_names == 1
        assert traded.lot_fit.below_lot_weight == pytest.approx(0.02)

    def test_reading_follows_the_lot_size_the_slate_was_planned_with(self):
        # TINY trades at 100: a target of 500 buys 5 shares, and less than one lot of 100.
        account = _account(cash=100_000.0)
        target, prices = {"600000": 0.20, "TINY": 0.005}, {"600000": 10.0, "TINY": 100.0}

        by_share = _plan(account, target, prices, lot_size=1, **_TRADE_EVERYTHING)
        by_lot = _plan(account, target, prices, lot_size=100, **_TRADE_EVERYTHING)

        assert by_share.lot_size == 1
        assert [(order.symbol, order.shares) for order in by_share.orders] == [
            ("600000", 2000),
            ("TINY", 5),
        ]
        assert by_share.lot_fit is not None
        assert by_share.lot_fit.below_lot_names == 0
        assert by_lot.lot_size == 100
        assert [order.symbol for order in by_lot.orders] == ["600000"]
        assert by_lot.lot_fit is not None
        assert by_lot.lot_fit.below_lot_names == 1
        assert by_lot.lot_fit.below_lot_weight == pytest.approx(0.005)

    @pytest.mark.parametrize(("market", "lot_size"), [("cn", 100), ("us", 1), ("hk", 1)])
    def test_lot_size_defaults_to_the_board_lot_of_the_account_market(
        self, market: MarketKind, lot_size: int
    ):
        plan = _plan(
            _account(cash=100_000.0, market=market), {"A": 0.20}, {"A": 10.0}, **_TRADE_EVERYTHING
        )

        assert plan.lot_size == lot_size

    @pytest.mark.parametrize("target", [{}, {"600000": 0.0}])
    def test_target_of_cash_alone_reads_as_no_target_name(self, target: dict):
        plan = _plan(_account(cash=100_000.0), target, _PRICES, **_TRADE_EVERYTHING)

        assert plan.orders == []
        assert plan.lot_fit == LotFit(0, 0.0, 0, 0.0, 0.0, 0.0)

    def test_target_that_named_positions_and_priced_none_has_no_reading(self):
        # Its reading would equal that of a target of cash alone, and it is not one.
        plan = _plan(
            _account(cash=100_000.0), {"600000": 0.20}, {"600519": 10.0}, **_TRADE_EVERYTHING
        )

        assert plan.orders == []
        assert plan.lot_fit is None

    def test_target_name_without_a_price_is_left_out_of_the_reading(self):
        plan = _plan(
            _account(cash=100_000.0), _WIDE, {"600000": 10.0}, lot_size=100, **_TRADE_EVERYTHING
        )

        assert plan.lot_fit is not None
        assert plan.lot_fit.target_names == 1
        assert plan.lot_fit.target_gross == pytest.approx(0.20)
        assert plan.lot_fit.below_lot_names == 0

    def test_account_without_equity_has_no_reading(self):
        plan = _plan(_account(cash=0.0), _WIDE, _PRICES, lot_size=100, **_TRADE_EVERYTHING)

        assert plan.orders == []
        assert plan.equity == 0.0
        assert plan.lot_fit is None

    def test_reading_is_taken_at_the_equity_of_the_account(self):
        # One lot of a 10.0 name costs 1,000, which a 2% target covers from 50,000 of equity.
        target = {"600000": 0.02}
        prices = {"600000": 10.0}

        small = _plan(_account(cash=40_000.0), target, prices, lot_size=100, **_TRADE_EVERYTHING)
        large = _plan(_account(cash=80_000.0), target, prices, lot_size=100, **_TRADE_EVERYTHING)

        assert (small.lot_fit.below_lot_names, small.lot_fit.below_lot_weight) == (1, 0.02)
        assert (large.lot_fit.below_lot_names, large.lot_fit.below_lot_weight) == (0, 0.0)
        assert [(order.symbol, order.shares) for order in small.orders] == []
        assert [(order.symbol, order.shares) for order in large.orders] == [("600000", 100)]

    def test_order_slate_is_the_plan_without_its_reading(self):
        account = _account(cash=100_000.0)
        config = RebalanceConfig(lot_size=100, **_TRADE_EVERYTHING)

        orders = plan_rebalance_orders(
            account, _WIDE, _PRICES, rebalance_id="reb-1", config=config, as_of="2026-12-04"
        )
        plan = plan_rebalance(
            account, _WIDE, _PRICES, rebalance_id="reb-1", config=config, as_of="2026-12-04"
        )

        assert orders == plan.orders
        assert [(order.side, order.symbol) for order in orders] == [("buy", "600000")]


def test_reading_block_starts_with_what_the_reading_was_measured_at():
    fit = LotFit(2, 0.205, 1, 0.005, 30_000_000.0, 5_000.0)

    block = lot_fit_block(fit, equity=100_000.0, lot_size=100)

    assert list(block) == [
        "fit_share",
        "lot_size",
        "equity",
        "target_names",
        "target_gross",
        "below_lot_names",
        "below_lot_weight",
        "capital_full_fit",
        "capital_fit_share",
        "min_trade_notional",
        "below_min_names",
        "below_min_weight",
    ]
    assert block["fit_share"] == FIT_SHARE
    assert block["lot_size"] == 100
    assert block["equity"] == 100_000.0
    assert block["below_lot_names"] == 1


class TestExecutionReport:
    def test_report_carries_the_reading_with_what_it_was_measured_at(self, tmp_path):
        ledger = QuantLedger(db_path=tmp_path / "oms.db")
        ledger.create_account("desk-1", "Desk", initial_cash=100_000.0, market="cn")

        report = PaperOMS(
            ledger=ledger, rebalance_config=RebalanceConfig(fit_target_to_capital=False)
        ).rebalance_to_weights("desk-1", _WIDE, _PRICES, rebalance_id="reb-1", as_of="2026-12-04")

        assert [fill.symbol for fill in report.fills] == ["600000"]
        assert report.lot_size == 100
        assert report.pre_equity == 100_000.0
        assert report.lot_fit is not None
        assert report.lot_fit.below_lot_names == 1
        assert report.lot_fit_reading() == {
            "fit_share": FIT_SHARE,
            "lot_size": 100,
            "equity": 100_000.0,
            "target_names": 2,
            "target_gross": pytest.approx(0.205),
            "below_lot_names": 1,
            "below_lot_weight": pytest.approx(0.005),
            "capital_full_fit": pytest.approx(30_000_000.0),
            "capital_fit_share": pytest.approx(5_000.0),
            "min_trade_notional": 500.0,
            "below_min_names": 0,
            "below_min_weight": 0.0,
        }

    def test_reading_is_null_when_nothing_was_measured(self, tmp_path):
        ledger = QuantLedger(db_path=tmp_path / "oms.db")
        ledger.create_account("desk-1", "Desk", initial_cash=1_000.0)

        report = PaperOMS(ledger=ledger).rebalance_to_weights(
            "desk-1", {"AAPL": 0.5}, {"MSFT": 10.0}, rebalance_id="reb-1", as_of="2026-12-04"
        )

        assert report.fills == []
        assert report.lot_fit is None
        assert report.lot_fit_reading() is None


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
    def _create_account(client: TestClient, account_id: str, market: str = "cn") -> None:
        created = client.post(
            "/api/quant/oms/accounts",
            json={
                "account_id": account_id,
                "name": f"Desk {account_id}",
                "initial_cash": 100_000,
                "market": market,
            },
        )
        assert created.status_code == 200

    @staticmethod
    def _rebalance(
        client: TestClient, account_id: str, target: dict, prices: dict, **extra: object
    ) -> dict:
        response = client.post(
            f"/api/quant/oms/accounts/{account_id}/rebalance",
            json={
                "rebalance_id": "reb-1",
                "as_of": "2026-12-04",
                "target_weights": target,
                "prices": prices,
                **extra,
            },
        )
        assert response.status_code == 200
        return response.json()

    def test_response_states_what_lots_kept_out_of_the_book(self, client):
        self._create_account(client, "cn-1")

        body = self._rebalance(client, "cn-1", _WIDE, _PRICES, fit_target_to_capital=False)

        assert len(body["fills"]) == 1
        assert body["rejected"] == []
        assert body["lot_fit"] == {
            "fit_share": 0.95,
            "lot_size": 100,
            "equity": 100_000.0,
            "target_names": 2,
            "target_gross": pytest.approx(0.205),
            "below_lot_names": 1,
            "below_lot_weight": pytest.approx(0.005),
            "capital_full_fit": pytest.approx(30_000_000.0),
            "capital_fit_share": pytest.approx(5_000.0),
            "min_trade_notional": 500.0,
            "below_min_names": 0,
            "below_min_weight": 0.0,
        }

    def test_lot_size_on_the_wire_is_the_one_the_slate_was_planned_with(self, client):
        self._create_account(client, "us-1", market="us")

        body = self._rebalance(
            client, "us-1", {"AAPL": 0.20, "MSFT": 0.10}, {"AAPL": 10.0, "MSFT": 50.0}
        )

        assert body["lot_fit"]["lot_size"] == 1
        assert body["lot_fit"]["below_lot_names"] == 0
        assert len(body["fills"]) == 2

    def test_target_of_cash_alone_is_stated_on_the_wire(self, client):
        self._create_account(client, "cn-1")

        body = self._rebalance(client, "cn-1", {}, {})

        assert body["fills"] == []
        assert body["lot_fit"] == {
            "fit_share": 0.95,
            "lot_size": 100,
            "equity": 100_000.0,
            "target_names": 0,
            "target_gross": 0.0,
            "below_lot_names": 0,
            "below_lot_weight": 0.0,
            "capital_full_fit": 0.0,
            "capital_fit_share": 0.0,
            "min_trade_notional": 500.0,
            "below_min_names": 0,
            "below_min_weight": 0.0,
        }

    def test_a_rebalance_with_nothing_to_measure_states_no_reading(self, client):
        self._create_account(client, "us-1", market="us")

        body = self._rebalance(client, "us-1", {"AAPL": 0.5}, {})

        assert body["fills"] == []
        assert body["lot_fit"] is None


class TestDailyCycle:
    @pytest.mark.asyncio
    async def test_cycle_report_states_what_lots_kept_out_of_the_book(self, tmp_path, make_panel):
        """A wide book on a small account: every name is below one lot, nothing trades."""
        panel = make_panel(end=DUE_DAY, market="cn")
        ledger = QuantLedger(db_path=tmp_path / "cycle.db")
        ledger.create_account("small-1", "Desk small", initial_cash=20_000.0, market="cn")
        # The mandate plans on the target as written, so that no name is fitted away.
        ledger.set_mandate("small-1", replace(_MANDATE, fit_target_to_capital=False))

        result = await run_paper_daily_cycle(
            ledger=ledger,
            loader=_loader(panel),
            marks_fetcher=_no_marks,
            actions_fetcher=_no_actions,
            now=datetime(2026, 12, 1, 16, 0),
        )

        [report] = result["accounts"]
        assert report["status"] == "rebalanced"
        assert report["fills"] == 0
        reading = report["lot_fit"]
        assert reading["lot_size"] == 100
        assert reading["fit_share"] == FIT_SHARE
        assert reading["equity"] == pytest.approx(20_000.0)
        # The target named positions, and one lot of each costs more than its target.
        assert reading["target_names"] >= 1
        assert reading["below_lot_names"] == reading["target_names"]
        assert reading["below_lot_weight"] == pytest.approx(reading["target_gross"])

    @pytest.mark.asyncio
    async def test_reading_is_on_every_rebalance_the_cycle_runs(self, tmp_path, make_panel):
        panel = make_panel(end=DUE_DAY)
        ledger = QuantLedger(db_path=tmp_path / "cycle.db")
        ledger.create_account("desk-1", "Desk", initial_cash=200_000.0)
        ledger.set_mandate("desk-1", _MANDATE)

        result = await run_paper_daily_cycle(
            ledger=ledger,
            loader=_loader(panel),
            marks_fetcher=_no_marks,
            actions_fetcher=_no_actions,
            now=datetime(2026, 12, 1, 16, 0),
        )

        [report] = result["accounts"]
        assert report["fills"] >= 1
        reading = report["lot_fit"]
        assert reading["lot_size"] == 1
        assert reading["target_names"] >= 1
        assert reading["below_lot_names"] == 0
        assert reading["below_lot_weight"] == 0.0
        assert reading["equity"] == pytest.approx(200_000.0)

    @pytest.mark.asyncio
    async def test_cycle_that_only_marks_the_account_states_no_reading(self, tmp_path, make_panel):
        panel = make_panel(end=QUIET_DAY)
        ledger = QuantLedger(db_path=tmp_path / "cycle.db")
        ledger.create_account("desk-1", "Desk", initial_cash=200_000.0)
        ledger.set_mandate("desk-1", _MANDATE)
        ledger.clear_pending_build("desk-1", _MANDATE)

        result = await run_paper_daily_cycle(
            ledger=ledger,
            loader=_loader(panel),
            marks_fetcher=_no_marks,
            actions_fetcher=_no_actions,
            now=datetime(2026, 12, 2, 16, 0),
        )

        [report] = result["accounts"]
        assert report["status"] == "marked"
        assert "lot_fit" not in report
