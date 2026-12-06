"""The capital fit on one paper rebalance: a target fitted to the account that holds it.

The rule itself lives in ``app/quant/portfolio/capital_fit.py`` and is covered in
``test_capital_fit.py``; the backtest engine's use of it in
``test_engine_capital_fit.py``, and the two paths under one rule set in
``test_paper_backtest_parity.py``. These tests are about the paper desk: where
the planner runs the fit, what a rebalance reports of it, what a mandate may ask
for, and what reaches the wire.
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import replace
from datetime import datetime

import numpy as np
import pytest
from fastapi.testclient import TestClient

from app.api.routes.quant import get_quant_ledger
from app.main import app
from app.quant.data.panel import MarketKind
from app.quant.execution.daily_cycle import run_paper_daily_cycle
from app.quant.execution.ledger import PaperOMS, QuantLedger, RebalanceExecutionReport
from app.quant.execution.mandate import PaperMandate
from app.quant.execution.models import NavSnapshot, PortfolioAccount, Position
from app.quant.execution.rebalancer import RebalanceConfig, plan_rebalance
from app.quant.portfolio.capital_fit import DEFAULT_MAX_WEIGHT, CapitalFit

# 2026-12-01 (Tue) follows 2026-11-30 (Mon, last November bar): a monthly execution day.
DUE_DAY = "2026-12-01"
# 2026-12-02 (Wed) follows 2026-12-01: no monthly execution.
QUIET_DAY = "2026-12-02"

# Ten names that each ask for one per cent of a 20,000 book. A lot of 100 shares
# costs 1,000 at 10.0, five per cent of the book: no name is held as asked for.
SMALL = 20_000.0
TEN_AT_ONE = {f"N{index}": 0.01 for index in range(10)}
AT_TEN = dict.fromkeys(TEN_AT_ONE, 10.0)
# The fit keeps the first two names and multiplies each by five: one lot apiece.
TWO_LOTS = [("buy", "N0", 100), ("buy", "N1", 100)]
FITTED = {
    "target_names": 10,
    "kept_names": 2,
    "target_gross": 0.10,
    "kept_weight": 0.02,
    "gross": 0.10,
    "scale": 5.0,
    "capped_names": 0,
    "max_weight": DEFAULT_MAX_WEIGHT,
}
FITTED_BLOCK = {"equity": SMALL, "lot_size": 100, **FITTED}

_MANDATE = PaperMandate(
    universe="us_core_leaders",
    strategies=("cross_sectional", "defensive"),
    rebalance_freq="monthly",
)
ACCOUNT_URL = "/api/quant/oms/accounts/auto-1"


def _account(
    cash: float,
    *,
    market: MarketKind = "cn",
    positions: dict[str, Position] | None = None,
    spent: float = 0.0,
) -> PortfolioAccount:
    """An account worth ``cash``: that much in cash, less what ``positions`` cost."""
    return PortfolioAccount(
        account_id="desk-1",
        name="Desk",
        market=market,
        initial_cash=cash,
        cash=cash - spent,
        peak_equity=cash,
        positions=positions or {},
    )


def _plan(account: PortfolioAccount, target: dict, prices: dict, **config):
    return plan_rebalance(
        account, target, prices, rebalance_id="reb-1", config=RebalanceConfig(**config)
    )


def _fitted(account: PortfolioAccount, target: dict, prices: dict, **config):
    return _plan(account, target, prices, fit_target_to_capital=True, **config)


def _reading(plan) -> dict:
    assert plan.capital_fit is not None
    return plan.capital_fit.as_dict()


def _slate(plan) -> list[tuple[str, str, int]]:
    return [(order.side, order.symbol, order.shares) for order in plan.orders]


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


async def _cycle(ledger: QuantLedger, panel, now: datetime) -> dict:
    """One run of the daily cycle; the report of its one account."""
    result = await run_paper_daily_cycle(
        ledger=ledger,
        loader=_loader(panel),
        marks_fetcher=_no_marks,
        actions_fetcher=_no_actions,
        now=now,
    )
    [report] = result["accounts"]
    return report


class TestRebalancePlan:
    def test_the_desk_fits_the_target_unless_the_config_turns_the_fit_off(self):
        assert RebalanceConfig().fit_target_to_capital is True
        assert RebalanceConfig().fit_max_weight == DEFAULT_MAX_WEIGHT == 0.25

        fitted = _plan(_account(SMALL), TEN_AT_ONE, AT_TEN)
        unfitted = _plan(_account(SMALL), TEN_AT_ONE, AT_TEN, fit_target_to_capital=False)

        assert _slate(fitted) == TWO_LOTS
        assert _reading(fitted) == pytest.approx(FITTED)
        assert unfitted.orders == []
        assert unfitted.capital_fit is None
        assert unfitted.lot_fit is not None
        assert unfitted.lot_fit.below_lot_names == 10

    def test_the_fit_keeps_the_names_the_equity_can_hold_and_the_slate_buys_them(self):
        # Z carries a weight and has no price, so it is not a name of the book.
        plan = _fitted(_account(SMALL), {**TEN_AT_ONE, "Z": 0.01}, AT_TEN)

        assert _slate(plan) == TWO_LOTS
        assert _reading(plan) == pytest.approx(FITTED)
        # The lot-fit reading is taken on the fitted book, which leaves no name out.
        assert plan.lot_fit is not None
        assert plan.lot_fit.target_names == 2
        assert plan.lot_fit.below_lot_names == 0
        assert plan.lot_fit.below_min_names == 0

    def test_a_one_share_lot_fits_the_names_the_minimum_trade_amount_lets_it_open(self):
        # Twenty shares of a name asked for one per cent are worth 200, under the
        # minimum: as asked for, no order reaches the market. The minimum needs
        # 50 shares, 2.5 % of the book, so four of the ten names fill the gross.
        plan = _fitted(_account(SMALL, market="us"), TEN_AT_ONE, AT_TEN)

        assert _slate(plan) == [("buy", f"N{index}", 50) for index in range(4)]
        assert _reading(plan) == pytest.approx(
            {
                "target_names": 10,
                "kept_names": 4,
                "target_gross": 0.10,
                "kept_weight": 0.04,
                "gross": 0.10,
                "scale": 2.5,
                "capped_names": 0,
                "max_weight": DEFAULT_MAX_WEIGHT,
            }
        )

    @pytest.mark.parametrize(("buffer", "gross"), [(0.0, 1.0), (0.01, 0.99), (0.5, 0.5)])
    def test_the_fit_reads_the_target_the_cash_buffer_cut_down(self, buffer, gross):
        # The target asks for 120 % of the equity and is cut to what the buffer
        # leaves before the fit reads it.
        plan = _fitted(
            _account(1_000_000.0),
            {"A": 0.60, "B": 0.60},
            {"A": 10.0, "B": 10.0},
            cash_buffer_pct=buffer,
        )

        reading = _reading(plan)
        assert reading["target_gross"] == pytest.approx(gross)
        assert reading["kept_names"] == 2
        assert reading["scale"] == pytest.approx(1.0)

    def test_the_fit_decides_which_names_are_in_the_book_before_the_deadband_reads_them(self):
        # B is held at 0.52 % of the book and is asked for 0.4 %: inside the band.
        # A lot of it costs all of 0.52 %, so the fit has no weight to spare on
        # it once A, which asks for 1.96 lots, is kept: B leaves, and A takes
        # the weight B was asked for.
        held = {"B": Position(symbol="B", shares=100, avg_cost=10.4, last_price=10.4)}
        account = _account(200_000.0, positions=held, spent=1_040.0)
        target, prices = {"A": 0.196, "B": 0.004}, {"A": 200.0, "B": 10.4}

        unfitted = _plan(account, target, prices, fit_target_to_capital=False)
        fitted = _plan(account, target, prices)

        assert _slate(unfitted) == [("buy", "A", 100)]
        assert unfitted.capital_fit is None
        assert _slate(fitted) == [("sell", "B", 100), ("buy", "A", 200)]
        assert _reading(fitted)["kept_names"] == 1
        assert fitted.lot_fit is not None
        assert fitted.lot_fit.target_names == 1

    def test_the_cap_a_kept_name_is_cut_to_is_the_one_the_config_names(self):
        account = _account(200_000.0)
        target, prices = {"A": 0.30}, {"A": 200.0}

        by_default = _fitted(account, target, prices)
        named = _fitted(account, target, prices, fit_max_weight=0.12)

        assert _slate(by_default) == [("buy", "A", 200)]
        assert _reading(by_default)["capped_names"] == 1
        assert _reading(by_default)["gross"] == pytest.approx(0.25)
        assert _slate(named) == [("buy", "A", 100)]
        assert _reading(named)["gross"] == pytest.approx(0.12)
        assert _reading(named)["max_weight"] == 0.12

    @pytest.mark.parametrize("cap", [0.0, -0.1, 1.01])
    def test_a_cap_out_of_range_is_refused(self, cap):
        with pytest.raises(ValueError, match="fit_max_weight must be in"):
            RebalanceConfig(fit_max_weight=cap)

    def test_an_account_without_equity_has_no_reading(self):
        plan = _fitted(_account(0.0), TEN_AT_ONE, AT_TEN)

        assert plan.orders == []
        assert plan.capital_fit is None
        assert plan.lot_fit is None

    def test_a_target_of_cash_alone_reads_zeros_under_the_fit(self):
        plan = _fitted(_account(SMALL), {}, AT_TEN)

        assert plan.orders == []
        assert plan.capital_fit == CapitalFit(0, 0, 0.0, 0.0, 0.0, 0.0, 0, DEFAULT_MAX_WEIGHT)

    def test_a_target_that_named_positions_and_priced_none_has_no_reading(self):
        # Its reading would equal that of a target of cash alone, and it is not one.
        plan = _fitted(_account(100_000.0), {"600000": 0.20}, {"600519": 10.0})

        assert plan.orders == []
        assert plan.capital_fit is None
        assert plan.lot_fit is None

    @pytest.mark.parametrize("seed", range(8))
    def test_the_slate_holds_every_name_the_fit_kept(self, seed):
        """Books at random equity levels: one buy a name, none left below a lot."""
        rng = np.random.default_rng(seed)
        for _ in range(5):
            names = [f"N{index:02d}" for index in range(40)]
            prices = {
                name: float(np.exp(rng.uniform(np.log(2.0), np.log(300.0)))) for name in names
            }
            raw = rng.uniform(0.2, 1.0, len(names))
            gross = float(rng.uniform(0.2, 0.95))
            weights = {name: gross * value / raw.sum() for name, value in zip(names, raw)}
            cash = float(np.exp(rng.uniform(np.log(20_000.0), np.log(2_000_000.0))))

            plan = _fitted(_account(cash), weights, prices, turnover_deadband=0.0)

            reading = _reading(plan)
            bought = [order.symbol for order in plan.orders]
            assert bought == sorted(bought)
            assert len(bought) == len(set(bought)) == reading["kept_names"]
            assert all(order.side == "buy" for order in plan.orders)
            assert all(order.shares % 100 == 0 for order in plan.orders)
            assert all(order.estimated_notional >= 500.0 for order in plan.orders)
            assert plan.lot_fit is not None
            assert plan.lot_fit.target_names == reading["kept_names"]
            assert plan.lot_fit.below_lot_names == 0
            assert plan.lot_fit.below_min_names == 0


class TestExecutionReport:
    def test_report_carries_the_fit_with_what_it_was_measured_at(self, tmp_path):
        ledger = QuantLedger(db_path=tmp_path / "oms.db")
        ledger.create_account("desk-1", "Desk", initial_cash=SMALL, market="cn")

        report = PaperOMS(ledger=ledger).rebalance_to_weights(
            "desk-1", TEN_AT_ONE, AT_TEN, rebalance_id="reb-1", as_of="2026-12-04"
        )

        assert [(fill.symbol, fill.shares) for fill in report.fills] == [("N0", 100), ("N1", 100)]
        assert report.rejected == []
        assert report.capital_fit is not None
        assert report.capital_fit_reading() == pytest.approx(FITTED_BLOCK)
        assert sorted(ledger.get_account("desk-1").positions) == ["N0", "N1"]

    def test_a_desk_whose_config_turns_the_fit_off_states_none(self, tmp_path):
        ledger = QuantLedger(db_path=tmp_path / "oms.db")
        ledger.create_account("desk-1", "Desk", initial_cash=SMALL, market="cn")
        oms = PaperOMS(ledger=ledger, rebalance_config=RebalanceConfig(fit_target_to_capital=False))

        report = oms.rebalance_to_weights(
            "desk-1", TEN_AT_ONE, AT_TEN, rebalance_id="reb-1", as_of="2026-12-04"
        )

        assert report.fills == []
        assert report.capital_fit is None
        assert report.capital_fit_reading() is None

    def test_a_report_built_without_the_fit_reads_none(self):
        # The fit is the last field a caller fills in. A report built without it
        # says the rule did not run, in the field and on the wire.
        report = RebalanceExecutionReport(
            rebalance_id="reb-1",
            account_id="desk-1",
            as_of="2026-12-04",
            planned_orders=[],
            approved_orders=[],
            rejected=[],
            fills=[],
            nav_snapshot=NavSnapshot(
                account_id="desk-1",
                as_of="2026-12-04",
                equity=SMALL,
                cash=SMALL,
                market_value=0.0,
                drawdown=0.0,
                daily_return=None,
                positions_count=0,
            ),
            lot_fit=None,
            lot_size=100,
            pre_equity=SMALL,
        )

        assert report.capital_fit is None
        assert report.capital_fit_reading() is None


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
    def _create_account(client: TestClient, account_id: str) -> None:
        created = client.post(
            "/api/quant/oms/accounts",
            json={
                "account_id": account_id,
                "name": f"Desk {account_id}",
                "initial_cash": SMALL,
                "market": "cn",
            },
        )
        assert created.status_code == 200

    @staticmethod
    def _rebalance(client: TestClient, account_id: str, **extra) -> dict:
        response = client.post(
            f"/api/quant/oms/accounts/{account_id}/rebalance",
            json={
                "rebalance_id": "reb-1",
                "as_of": "2026-12-04",
                "target_weights": TEN_AT_ONE,
                "prices": AT_TEN,
                **extra,
            },
        )
        assert response.status_code == 200
        return response.json()

    def test_a_request_that_names_no_switch_is_fitted(self, client):
        self._create_account(client, "cn-1")

        body = self._rebalance(client, "cn-1")

        assert len(body["fills"]) == 2
        assert body["rejected"] == []
        assert body["capital_fit"] == pytest.approx(FITTED_BLOCK)
        assert body["lot_fit"]["below_lot_names"] == 0

    def test_a_request_that_turns_the_fit_off_states_no_reading(self, client):
        self._create_account(client, "cn-1")

        body = self._rebalance(client, "cn-1", fit_target_to_capital=False)

        assert body["fills"] == []
        assert body["capital_fit"] is None
        assert body["lot_fit"]["below_lot_names"] == 10

    def test_the_fit_reaches_the_response(self, client):
        self._create_account(client, "cn-1")

        body = self._rebalance(client, "cn-1", fit_target_to_capital=True)

        assert len(body["fills"]) == 2
        assert body["rejected"] == []
        assert body["capital_fit"] == pytest.approx(FITTED_BLOCK)
        assert body["lot_fit"]["below_lot_names"] == 0

    def test_the_cap_is_the_single_weight_limit_the_request_names(self, client):
        self._create_account(client, "cn-1")

        body = self._rebalance(client, "cn-1", fit_target_to_capital=True, max_single_weight=0.06)

        assert len(body["fills"]) == 2
        assert body["capital_fit"]["max_weight"] == 0.06


class TestTheMandate:
    def test_a_mandate_asks_for_the_fit_unless_it_says_otherwise(self):
        assert _MANDATE.fit_target_to_capital is True
        assert _MANDATE.to_dict()["fit_target_to_capital"] is True
        plain = PaperMandate.from_dict({"universe": "us_core_leaders"})
        assert plain.fit_target_to_capital is True
        off = PaperMandate.from_dict(
            {"universe": "us_core_leaders", "fit_target_to_capital": False}
        )
        assert off.fit_target_to_capital is False

    def test_a_mandate_saved_before_the_field_existed_is_still_recognised(self, tmp_path):
        ledger = QuantLedger(db_path=tmp_path / "legacy.db")
        ledger.create_account("old-1", "Old Desk", initial_cash=100_000.0)
        ledger.set_mandate("old-1", _MANDATE)
        older = {
            key: value
            for key, value in _MANDATE.to_dict().items()
            if key != "fit_target_to_capital"
        }
        raw = sqlite3.connect(tmp_path / "legacy.db")
        raw.execute(
            "UPDATE quant_account_mandates SET config_json = ? WHERE account_id = 'old-1'",
            (json.dumps(older, sort_keys=True),),
        )
        raw.commit()
        raw.close()

        stored = ledger.get_mandate("old-1")

        assert stored is not None
        # The row carries no switch, so it reads as the desk's default.
        assert stored.fit_target_to_capital is True
        assert ledger.needs_build("old-1") is True
        # The mandate as the code holds it today is the one the older row stores.
        assert ledger.clear_pending_build("old-1", _MANDATE) is True
        assert ledger.needs_build("old-1") is False


class TestMandateEndpoint:
    @pytest.fixture()
    def client(self, tmp_path):
        """HTTP client over a fresh ledger. Saving a mandate loads no market panel."""
        ledger = QuantLedger(db_path=tmp_path / "mandate_api.db")
        app.dependency_overrides[get_quant_ledger] = lambda: ledger
        try:
            with TestClient(app) as test_client:
                yield test_client
        finally:
            app.dependency_overrides.pop(get_quant_ledger, None)

    @staticmethod
    def _create_account(client: TestClient) -> None:
        created = client.post(
            "/api/quant/oms/accounts",
            json={
                "account_id": "auto-1",
                "name": "Desk auto-1",
                "initial_cash": 200_000,
                "market": "us",
            },
        )
        assert created.status_code == 200

    def test_a_saved_mandate_round_trips_the_fit(self, client):
        self._create_account(client)
        url = f"{ACCOUNT_URL}/mandate"

        asked = client.put(url, json={"universe": "us_core_leaders", "fit_target_to_capital": True})

        assert asked.status_code == 200
        assert asked.json()["mandate"]["fit_target_to_capital"] is True
        assert client.get(ACCOUNT_URL).json()["mandate"]["fit_target_to_capital"] is True

        plain = client.put(url, json={"universe": "us_core_leaders"})

        assert plain.status_code == 200
        assert plain.json()["mandate"]["fit_target_to_capital"] is True

        off = client.put(url, json={"universe": "us_core_leaders", "fit_target_to_capital": False})

        assert off.status_code == 200
        assert off.json()["mandate"]["fit_target_to_capital"] is False
        assert client.get(ACCOUNT_URL).json()["mandate"]["fit_target_to_capital"] is False


class TestDailyCycle:
    @pytest.mark.asyncio
    async def test_a_cycle_under_a_mandate_that_asks_for_the_fit_states_what_it_kept(
        self, tmp_path, make_panel
    ):
        panel = make_panel(end=DUE_DAY, market="cn")
        ledger = QuantLedger(db_path=tmp_path / "cycle.db")
        ledger.create_account("desk-1", "Desk", initial_cash=60_000.0, market="cn")
        ledger.set_mandate("desk-1", replace(_MANDATE, fit_target_to_capital=True))

        report = await _cycle(ledger, panel, datetime(2026, 12, 1, 16, 0))

        assert report["status"] == "rebalanced"
        assert report["fills"] >= 1
        reading = report["capital_fit"]
        assert reading["lot_size"] == 100
        assert reading["equity"] == pytest.approx(60_000.0)
        assert reading["max_weight"] == 0.25
        assert reading["target_names"] >= 1
        assert reading["kept_names"] >= 1
        # The lot-fit reading is taken on the fitted book: it names what the fit kept.
        assert report["lot_fit"]["target_names"] == reading["kept_names"]
        assert report["lot_fit"]["below_lot_names"] == 0

    @pytest.mark.asyncio
    async def test_the_cap_the_cycle_fits_under_is_the_mandates_weight_limit(
        self, tmp_path, make_panel
    ):
        panel = make_panel(end=DUE_DAY, market="cn")
        ledger = QuantLedger(db_path=tmp_path / "cycle.db")
        ledger.create_account("desk-1", "Desk", initial_cash=200_000.0, market="cn")
        ledger.set_mandate(
            "desk-1", replace(_MANDATE, fit_target_to_capital=True, max_single_weight=0.10)
        )

        report = await _cycle(ledger, panel, datetime(2026, 12, 1, 16, 0))

        assert report["status"] == "rebalanced"
        reading = report["capital_fit"]
        assert reading["max_weight"] == 0.10
        assert reading["target_names"] >= 1
        assert 0 <= reading["kept_names"] <= reading["target_names"]

    @pytest.mark.asyncio
    async def test_a_cycle_under_a_mandate_that_names_no_switch_states_what_the_fit_kept(
        self, tmp_path, make_panel
    ):
        panel = make_panel(end=DUE_DAY, market="cn")
        ledger = QuantLedger(db_path=tmp_path / "cycle.db")
        ledger.create_account("desk-1", "Desk", initial_cash=60_000.0, market="cn")
        ledger.set_mandate("desk-1", _MANDATE)

        report = await _cycle(ledger, panel, datetime(2026, 12, 1, 16, 0))

        assert report["status"] == "rebalanced"
        reading = report["capital_fit"]
        assert reading["lot_size"] == 100
        assert reading["max_weight"] == 0.25
        assert 0 <= reading["kept_names"] <= reading["target_names"]

    @pytest.mark.asyncio
    async def test_a_cycle_under_a_mandate_that_turns_the_fit_off_states_none(
        self, tmp_path, make_panel
    ):
        panel = make_panel(end=DUE_DAY, market="cn")
        ledger = QuantLedger(db_path=tmp_path / "cycle.db")
        ledger.create_account("small-1", "Desk small", initial_cash=20_000.0, market="cn")
        ledger.set_mandate("small-1", replace(_MANDATE, fit_target_to_capital=False))

        report = await _cycle(ledger, panel, datetime(2026, 12, 1, 16, 0))

        assert report["status"] == "rebalanced"
        assert report["capital_fit"] is None

    @pytest.mark.asyncio
    async def test_a_cycle_that_only_marks_the_account_states_no_fit(self, tmp_path, make_panel):
        panel = make_panel(end=QUIET_DAY)
        ledger = QuantLedger(db_path=tmp_path / "cycle.db")
        ledger.create_account("desk-1", "Desk", initial_cash=200_000.0)
        asking = replace(_MANDATE, fit_target_to_capital=True)
        ledger.set_mandate("desk-1", asking)
        ledger.clear_pending_build("desk-1", asking)

        report = await _cycle(ledger, panel, datetime(2026, 12, 2, 16, 0))

        assert report["status"] == "marked"
        assert "capital_fit" not in report
