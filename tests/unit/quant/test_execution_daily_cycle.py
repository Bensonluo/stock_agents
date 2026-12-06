"""Tests for the automated paper-trading daily cycle (mark, signal, rebalance)."""

from __future__ import annotations

import asyncio
from dataclasses import replace
from datetime import datetime

import pytest

from app.quant.data.marks import SymbolMark
from app.quant.execution import daily_cycle
from app.quant.execution.corporate_actions import CorporateActionEvent
from app.quant.execution.daily_cycle import (
    PaperCycleState,
    auto_rebalance_id,
    is_execution_day,
    run_paper_daily_cycle,
)
from app.quant.execution.ledger import PaperOMS, QuantLedger
from app.quant.execution.mandate import PaperMandate
from app.quant.execution.rebalancer import RebalanceConfig
from app.quant.execution.risk_gate import PreTradeRiskGate, PreTradeRiskLimits

# 2026-12-01 (Tue) follows 2026-11-30 (Mon, last November bar): a monthly execution day.
DUE_DAY = "2026-12-01"
# 2026-12-02 (Wed) follows 2026-12-01: no monthly execution.
QUIET_DAY = "2026-12-02"

_MANDATE = PaperMandate(
    universe="us_core_leaders",
    strategies=("cross_sectional", "defensive"),
    rebalance_freq="monthly",
)


def _loader(panel):
    """Fake universe loader that always serves ``panel`` and records its keyword arguments."""
    calls: list[dict] = []

    async def _load(**kwargs):
        calls.append(kwargs)
        return panel, {
            "universe": kwargs.get("universe"),
            "market": panel.market,
            "bars": panel.n_bars,
        }

    _load.calls = calls  # type: ignore[attr-defined]
    return _load


def _marks(table: dict[str, SymbolMark | None]):
    """Fake mark fetcher serving ``table`` and recording requested symbols."""
    calls: list[list[str]] = []

    async def _fetch(symbols, **kwargs):
        calls.append(list(symbols))
        return {sym: table.get(sym) for sym in symbols}

    _fetch.calls = calls  # type: ignore[attr-defined]
    return _fetch


async def _no_marks(symbols, **kwargs):
    return {}


def _seed_oms(ledger: QuantLedger) -> PaperOMS:
    """Permissive OMS used only to arrange opening positions before a cycle runs.

    It plans on the target as written, so that a test decides the opening book.
    """
    return PaperOMS(
        ledger=ledger,
        risk_gate=PreTradeRiskGate(
            PreTradeRiskLimits(
                max_single_weight=1.0,
                max_single_order_pct=1.0,
                max_sector_weight=None,
                max_drawdown_kill_switch=1.0,
            )
        ),
        rebalance_config=RebalanceConfig(fit_target_to_capital=False),
    )


def _account(
    ledger: QuantLedger,
    account_id: str,
    mandate: PaperMandate | None = _MANDATE,
    *,
    built: bool = False,
) -> None:
    """Create an account; ``built`` marks its mandate as already applied to the book."""
    ledger.create_account(account_id, f"Desk {account_id}", initial_cash=200_000.0)
    if mandate is not None:
        ledger.set_mandate(account_id, mandate)
        if built:
            ledger.clear_pending_build(account_id, mandate)


async def _run(ledger, loader, marks_fetcher=_no_marks, actions_fetcher=None, **kwargs):
    return await run_paper_daily_cycle(
        ledger=ledger,
        loader=loader,
        marks_fetcher=marks_fetcher,
        actions_fetcher=actions_fetcher,
        **kwargs,
    )


def _at(panel) -> datetime:
    """A wall-clock moment shortly after the panel's last bar closed."""
    return datetime.fromisoformat(f"{panel.dates[-1]:%Y-%m-%d}T16:00:00")


class TestExecutionDayDetection:
    def test_monthly_signal_on_penultimate_bar_means_execute_on_last_bar(self, make_panel):
        due = make_panel(end=DUE_DAY)
        quiet = make_panel(end=QUIET_DAY)

        assert is_execution_day(due, "monthly") is True
        assert is_execution_day(quiet, "monthly") is False
        # "daily" trades on every bar; weekly only after a week has just ended.
        assert is_execution_day(quiet, "daily") is True
        assert is_execution_day(due, "weekly") is False
        assert is_execution_day(make_panel(end="2026-12-07"), "weekly") is True

    def test_short_panel_is_never_an_execution_day(self, make_panel):
        full = make_panel(end=DUE_DAY)
        tiny = full.slice_until(full.dates[0])

        assert tiny.n_bars == 1
        assert is_execution_day(tiny, "monthly") is False
        assert is_execution_day(tiny, "daily") is False

    def test_rebalance_id_is_derived_from_the_trading_date(self):
        assert auto_rebalance_id("2026-12-01") == "auto-2026-12-01"


class TestDailyCycle:
    @pytest.mark.asyncio
    async def test_due_day_executes_at_open_then_marks_at_close(self, tmp_path, make_panel):
        panel = make_panel(end=DUE_DAY, last_open_ratio=0.98)
        ledger = QuantLedger(db_path=tmp_path / "cycle.db")
        _account(ledger, "a-1")
        loader = _loader(panel)

        result = await _run(ledger, loader, now=datetime(2026, 12, 1, 16, 0))

        [report] = result["accounts"]
        assert result["ran_at"] == "2026-12-01T16:00:00"
        assert result["as_of"] == DUE_DAY
        assert result["summary"] == {
            "total": 1,
            "marked": 0,
            "rebalanced": 1,
            "skipped": 0,
            "failed": 0,
        }
        assert report["status"] == "rebalanced"
        assert report["rebalance_due"] is True
        assert report["rebalance_id"] == "auto-2026-12-01"
        assert report["fills"] >= 1
        assert report["nav"]["turnover"] > 0
        # The signal is computed strictly from bars before the execution day.
        assert report["signal_meta"]["as_of_bar"] == "2026-11-30"
        assert report["signal_meta"]["drawdown_scale"] == 1.0
        assert loader.calls == [{"universe": "us_core_leaders", "symbols": None, "period": "2y"}]

        # Orders filled near the execution-day open (2% below the close, plus costs)...
        opens = panel.open.iloc[-1]
        closes = panel.close.iloc[-1]
        for fill in ledger.list_fills("a-1"):
            assert abs(fill["fill_price"] / float(opens[fill["symbol"]]) - 1.0) < 0.005
        # ...while the ledger's closing mark is the same day's close.
        for sym, pos in ledger.get_account("a-1").positions.items():
            assert pos.last_price == pytest.approx(float(closes[sym]))
        assert ledger.get_nav_row("a-1", DUE_DAY)["turnover"] == pytest.approx(
            report["nav"]["turnover"]
        )

    @pytest.mark.asyncio
    async def test_rerunning_the_same_day_applies_no_second_rebalance(self, tmp_path, make_panel):
        panel = make_panel(end=DUE_DAY)
        ledger = QuantLedger(db_path=tmp_path / "cycle.db")
        _account(ledger, "a-1")
        loader = _loader(panel)
        now = datetime(2026, 12, 1, 16, 0)
        await _run(ledger, loader, now=now)
        fills_before = len(ledger.list_fills("a-1"))

        again = await _run(ledger, loader, now=datetime(2026, 12, 1, 18, 30))

        [report] = again["accounts"]
        assert report["status"] == "marked"
        assert report["reason"] == "already_applied"
        assert report["rebalance_due"] is True
        assert report["fills"] == 0
        assert len(ledger.list_fills("a-1")) == fills_before
        # Re-marking the same date keeps the turnover the rebalance recorded.
        assert ledger.get_nav_row("a-1", DUE_DAY)["turnover"] > 0

    @pytest.mark.asyncio
    async def test_quiet_day_only_marks_to_market(self, tmp_path, make_panel):
        panel = make_panel(end=QUIET_DAY)
        ledger = QuantLedger(db_path=tmp_path / "cycle.db")
        _account(ledger, "a-1", built=True)
        loader = _loader(panel)

        result = await _run(ledger, loader, now=_at(panel))

        [report] = result["accounts"]
        assert report["status"] == "marked"
        assert report["reason"] is None
        assert report["rebalance_due"] is False
        assert report["rebalance_trigger"] is None
        assert report["nav"]["as_of"] == QUIET_DAY
        assert report["nav"]["equity"] == pytest.approx(200_000.0)
        assert ledger.list_orders("a-1") == []
        # Nothing of an allocation: a day that only marks states just its data.
        assert report["signal_meta"] == {
            "data_meta": {"universe": "us_core_leaders", "market": "us", "bars": panel.n_bars}
        }

    @pytest.mark.asyncio
    async def test_operator_kill_switch_pauses_rebalancing_but_still_marks(
        self, tmp_path, make_panel
    ):
        panel = make_panel(end=DUE_DAY)
        ledger = QuantLedger(db_path=tmp_path / "cycle.db")
        _account(ledger, "a-1")
        ledger.set_kill_switch("a-1", active=True)

        result = await _run(ledger, _loader(panel), now=_at(panel))

        [report] = result["accounts"]
        assert report["status"] == "marked"
        assert report["reason"] == "kill_switch_active"
        assert report["rebalance_due"] is True
        assert report["fills"] == 0
        assert ledger.list_orders("a-1") == []
        assert ledger.get_nav_row("a-1", DUE_DAY) is not None

    @pytest.mark.asyncio
    async def test_accounts_without_an_enabled_mandate_are_skipped(self, tmp_path, make_panel):
        ledger = QuantLedger(db_path=tmp_path / "cycle.db")
        _account(ledger, "bare", mandate=None)
        _account(ledger, "paused", mandate=replace(_MANDATE, enabled=False))
        loader = _loader(make_panel(end=QUIET_DAY))
        now = datetime(2026, 12, 2, 16, 0)

        # A paused mandate is reported; accounts never given a mandate are out of scope.
        everything = await _run(ledger, loader, now=now)
        assert everything["summary"] == {
            "total": 1,
            "marked": 0,
            "rebalanced": 0,
            "skipped": 1,
            "failed": 0,
        }
        assert [(r["account_id"], r["reason"]) for r in everything["accounts"]] == [
            ("paused", "mandate_disabled")
        ]

        # Asking for one account by name names the reason it was not traded.
        bare = await _run(ledger, loader, account_id="bare", now=now)
        assert [(r["status"], r["reason"]) for r in bare["accounts"]] == [("skipped", "no_mandate")]
        assert loader.calls == []

    @pytest.mark.asyncio
    async def test_single_account_filter_and_unknown_account(self, tmp_path, make_panel):
        panel = make_panel(end=QUIET_DAY)
        ledger = QuantLedger(db_path=tmp_path / "cycle.db")
        _account(ledger, "one", built=True)
        _account(ledger, "two", built=True)

        only = await _run(ledger, _loader(panel), account_id="two", now=_at(panel))
        ghost = await _run(ledger, _loader(panel), account_id="ghost", now=_at(panel))

        assert [r["account_id"] for r in only["accounts"]] == ["two"]
        assert only["summary"]["marked"] == 1
        assert ghost["accounts"][0]["status"] == "failed"
        assert ghost["accounts"][0]["reason"] == "unknown_account"
        assert ghost["as_of"] is None

    @pytest.mark.asyncio
    async def test_failures_are_isolated_per_account_and_per_universe(
        self, tmp_path, make_panel, monkeypatch
    ):
        panel = make_panel(end=DUE_DAY)
        ledger = QuantLedger(db_path=tmp_path / "cycle.db")
        _account(ledger, "good")
        _account(ledger, "shared")
        _account(ledger, "broken")
        ledger.set_mandate("broken", PaperMandate(symbols=("TSLA",), strategies=("defensive",)))
        real_signal = daily_cycle.compute_live_target_weights
        signal_calls: list[int] = []

        def _second_call_fails(*args, **kwargs):
            signal_calls.append(1)
            if len(signal_calls) == 2:
                raise RuntimeError("signal blew up")
            return real_signal(*args, **kwargs)

        monkeypatch.setattr(daily_cycle, "compute_live_target_weights", _second_call_fails)
        loads: list[dict] = []

        async def _loader(**kwargs):
            loads.append(dict(kwargs))
            if kwargs.get("symbols") == ["TSLA"]:
                raise ValueError("No symbols loaded with >= 30 bars")
            return panel, {"universe": kwargs.get("universe"), "bars": panel.n_bars}

        result = await _run(ledger, _loader, now=_at(panel))

        by_id = {r["account_id"]: r for r in result["accounts"]}
        assert by_id["good"]["status"] == "rebalanced"
        assert by_id["shared"]["status"] == "failed"
        assert by_id["shared"]["error"] == "signal blew up"
        assert by_id["broken"]["status"] == "failed"
        assert by_id["broken"]["reason"] == "panel_load_failed"
        assert "No symbols loaded" in by_id["broken"]["error"]
        assert result["summary"] == {
            "total": 3,
            "marked": 0,
            "rebalanced": 1,
            "skipped": 0,
            "failed": 2,
        }
        # The two accounts sharing a panel key load the universe once.
        assert [load["universe"] for load in loads] == ["us_core_leaders", None]

    @pytest.mark.asyncio
    async def test_an_index_universe_mandate_is_loaded_by_its_name(self, tmp_path, make_panel):
        """The cycle passes the name on; reading the members is the loader's work."""
        panel = make_panel(end=DUE_DAY)
        ledger = QuantLedger(db_path=tmp_path / "cycle.db")
        _account(
            ledger,
            "index",
            PaperMandate(universe="cn_csi300_index", strategies=("defensive",)),
        )
        loader = _loader(panel)

        result = await _run(ledger, loader, now=_at(panel))

        assert result["accounts"][0]["status"] == "rebalanced"
        assert loader.calls == [{"universe": "cn_csi300_index", "symbols": None, "period": "2y"}]

    @pytest.mark.asyncio
    async def test_holding_outside_the_universe_is_valued_from_marks(self, tmp_path, make_panel):
        panel = make_panel(end=QUIET_DAY)
        fresh = _marks({"TSLA": SymbolMark("TSLA", QUIET_DAY, 210.0)})
        stale = _marks({"TSLA": SymbolMark("TSLA", "2026-12-01", 205.0)})
        gone = _marks({})
        aapl_open = float(panel.open["AAPL"].iloc[-1])
        ledgers = []
        for name in ("fresh", "stale", "gone"):
            ledger = QuantLedger(db_path=tmp_path / f"{name}.db")
            _account(ledger, name, built=True)
            # The in-panel holding keeps the account priceable when TSLA's mark is unusable.
            _seed_oms(ledger).rebalance_to_weights(
                name,
                {"AAPL": 0.05, "TSLA": 0.01},
                {"AAPL": aapl_open, "TSLA": 200.0},
                rebalance_id="seed",
                as_of="2026-11-20",
            )
            ledgers.append(ledger)
        stored_price = ledgers[2].get_account("gone").positions["TSLA"].last_price

        results = [
            (await _run(ledger, _loader(panel), marks_fetcher=fetcher, now=_at(panel)))["accounts"][
                0
            ]
            for ledger, fetcher in zip(ledgers, (fresh, stale, gone), strict=True)
        ]
        shares = ledgers[0].get_account("fresh").positions["TSLA"].shares
        market_values = [r["nav"]["market_value"] for r in results]

        assert fresh.calls == [["TSLA"]]
        assert results[0]["missing_symbols"] == [] and results[0]["stale_symbols"] == []
        assert results[1]["stale_symbols"] == ["TSLA"]
        assert results[2]["missing_symbols"] == ["TSLA"]
        # The accounts differ only in TSLA's valuation: the fresh mark, then the
        # stale mark, then (without a mark) the last stored price.
        assert market_values[0] - market_values[1] == pytest.approx((210.0 - 205.0) * shares)
        assert market_values[1] - market_values[2] == pytest.approx((205.0 - stored_price) * shares)

    @pytest.mark.asyncio
    async def test_out_of_universe_holding_is_sold_only_against_a_fresh_mark(
        self, tmp_path, make_panel
    ):
        panel = make_panel(end=DUE_DAY)
        marks = {
            "fresh": SymbolMark("TSLA", DUE_DAY, 210.0),
            "stale": SymbolMark("TSLA", "2026-11-30", 205.0),
        }
        aapl_open = float(panel.open["AAPL"].iloc[-1])
        outputs = []
        for name, mark in marks.items():
            ledger = QuantLedger(db_path=tmp_path / f"{name}.db")
            _account(ledger, name)
            # The in-panel holding keeps the account priceable when TSLA's mark is stale.
            _seed_oms(ledger).rebalance_to_weights(
                name,
                {"AAPL": 0.05, "TSLA": 0.01},
                {"AAPL": aapl_open, "TSLA": 200.0},
                rebalance_id="seed",
                as_of="2026-11-20",
            )
            report = (await _run(ledger, _loader(panel), _marks({"TSLA": mark}), now=_at(panel)))[
                "accounts"
            ][0]
            outputs.append((ledger, report))

        (fresh_ledger, fresh_report), (stale_ledger, stale_report) = outputs
        fresh_sells = [
            f for f in fresh_ledger.list_fills("fresh") if f["rebalance_id"].startswith("auto")
        ]
        assert any(f["symbol"] == "TSLA" and f["side"] == "sell" for f in fresh_sells)
        assert fresh_report["blocked_symbols"] == []
        stale_sells = [
            f for f in stale_ledger.list_fills("stale") if f["rebalance_id"].startswith("auto")
        ]
        assert not any(f["symbol"] == "TSLA" for f in stale_sells)
        assert "TSLA" in stale_report["blocked_symbols"]
        assert stale_report["stale_symbols"] == ["TSLA"]

    @pytest.mark.asyncio
    async def test_no_fresh_mark_for_any_holding_fails_before_writing(self, tmp_path, make_panel):
        panel = make_panel(end=QUIET_DAY)
        ledger = QuantLedger(db_path=tmp_path / "cycle.db")
        _account(ledger, "a-1")
        _seed_oms(ledger).rebalance_to_weights(
            "a-1", {"TSLA": 0.01}, {"TSLA": 200.0}, rebalance_id="seed", as_of="2026-11-20"
        )

        result = await _run(ledger, _loader(panel), _marks({}), now=_at(panel))

        [report] = result["accounts"]
        assert report["status"] == "failed"
        assert report["reason"] == "no_fresh_marks"
        assert report["nav"] is None
        assert ledger.get_nav_row("a-1", QUIET_DAY) is None
        assert result["summary"]["failed"] == 1

    @pytest.mark.asyncio
    async def test_drawdown_scales_targets_and_gate_blocks_buys_on_breach(
        self, tmp_path, make_panel
    ):
        panel = make_panel(end=DUE_DAY)
        top = float(panel.open["AAPL"].iloc[-1]) * 2.0
        outputs = []
        for name, kill in (("floored", 0.60), ("breach", 0.20)):
            ledger = QuantLedger(db_path=tmp_path / f"{name}.db")
            _account(
                ledger,
                name,
                replace(_MANDATE, max_drawdown_kill_switch=kill, fit_target_to_capital=False),
            )
            oms = _seed_oms(ledger)
            oms.rebalance_to_weights(
                name, {"AAPL": 0.95}, {"AAPL": top}, rebalance_id="seed", as_of="2026-11-19"
            )
            # Bleed 10% a day for a week so each stored mark stays inside the price collar.
            px = top
            for day in (
                "2026-11-20",
                "2026-11-23",
                "2026-11-24",
                "2026-11-25",
                "2026-11-26",
                "2026-11-27",
                "2026-11-30",
            ):
                px *= 0.9
                oms.mark_to_market(name, {"AAPL": px}, as_of=day)
            report = (await _run(ledger, _loader(panel), now=_at(panel)))["accounts"][0]
            outputs.append((ledger, report))

        (floored_ledger, floored), (_, breach) = outputs
        assert floored["status"] == "rebalanced"
        assert floored["drawdown"] == pytest.approx(0.475, abs=0.02)
        assert floored["drawdown_breach"] is False
        assert floored["signal_meta"]["drawdown_scale"] == 0.25
        auto_fills = [
            f for f in floored_ledger.list_fills("floored") if f["rebalance_id"].startswith("auto")
        ]
        assert any(f["side"] == "sell" for f in auto_fills)

        assert breach["drawdown_breach"] is True
        assert breach["signal_meta"]["drawdown_scale"] == 0.25
        assert any(
            any("drawdown_kill_switch" in v for v in r["violations"]) and r["side"] == "buy"
            for r in breach["rejected_orders"]
        )

    @pytest.mark.asyncio
    async def test_future_dated_bar_is_rejected(self, tmp_path, make_panel):
        panel = make_panel(end=DUE_DAY)
        ledger = QuantLedger(db_path=tmp_path / "cycle.db")
        _account(ledger, "a-1")

        result = await _run(ledger, _loader(panel), now=datetime(2026, 11, 30, 16, 0))

        [report] = result["accounts"]
        assert report["status"] == "failed"
        assert report["reason"] == "future_dated_bar"
        assert ledger.get_nav_row("a-1", DUE_DAY) is None


class TestBuildOnSave:
    """A mandate saved since the account's last rebalance is built at the next cycle."""

    @pytest.mark.asyncio
    async def test_a_freshly_saved_mandate_is_built_off_schedule(self, tmp_path, make_panel):
        ledger = QuantLedger(db_path=tmp_path / "cycle.db")
        _account(ledger, "a-1")
        panel = make_panel(end=QUIET_DAY)

        built = (await _run(ledger, _loader(panel), now=_at(panel)))["accounts"][0]

        assert built["status"] == "rebalanced"
        assert built["reason"] is None
        assert built["rebalance_due"] is True
        assert built["rebalance_trigger"] == "mandate_saved"
        assert built["rebalance_id"] == "auto-2026-12-02"
        assert built["fills"] >= 1
        assert ledger.get_account("a-1").positions != {}
        assert ledger.needs_build("a-1") is False

        # A monthly mandate then waits for its schedule: the following days only mark.
        for day in ("2026-12-03", "2026-12-04"):
            later = make_panel(end=day)
            report = (await _run(ledger, _loader(later), now=_at(later)))["accounts"][0]
            assert report["status"] == "marked"
            assert report["rebalance_due"] is False
            assert report["rebalance_trigger"] is None
            assert report["fills"] == 0

    @pytest.mark.asyncio
    async def test_a_due_scheduled_rebalance_also_settles_a_mandate_saved_the_same_day(
        self, tmp_path, make_panel
    ):
        ledger = QuantLedger(db_path=tmp_path / "cycle.db")
        _account(ledger, "a-1")
        today = make_panel(end=DUE_DAY)

        due = (await _run(ledger, _loader(today), now=_at(today)))["accounts"][0]

        assert due["status"] == "rebalanced"
        assert due["rebalance_trigger"] == "schedule"
        assert ledger.needs_build("a-1") is False
        # One rebalance settles both: no second, off-schedule build on the next day.
        tomorrow = make_panel(end=QUIET_DAY)
        after = (await _run(ledger, _loader(tomorrow), now=_at(tomorrow)))["accounts"][0]
        assert after["status"] == "marked"
        assert after["rebalance_trigger"] is None

    @pytest.mark.asyncio
    async def test_a_mandate_saved_after_today_s_build_waits_for_the_next_cycle(
        self, tmp_path, make_panel
    ):
        ledger = QuantLedger(db_path=tmp_path / "cycle.db")
        _account(ledger, "a-1")
        today = make_panel(end=QUIET_DAY)
        first = (await _run(ledger, _loader(today), now=_at(today)))["accounts"][0]
        fills_before = len(ledger.list_fills("a-1"))

        ledger.set_mandate("a-1", replace(_MANDATE, strategies=("defensive",)))
        same_day = (await _run(ledger, _loader(today), now=_at(today)))["accounts"][0]

        # Today's book is already traded, so the revised mandate is still owed...
        assert same_day["status"] == "marked"
        assert same_day["reason"] == "already_applied"
        assert same_day["rebalance_trigger"] == "mandate_saved"
        assert len(ledger.list_fills("a-1")) == fills_before
        assert ledger.needs_build("a-1") is True
        assert first["fills"] >= 1

        # ...and is applied on the next trading date, whatever the schedule says.
        tomorrow = make_panel(end="2026-12-03")
        built = (await _run(ledger, _loader(tomorrow), now=_at(tomorrow)))["accounts"][0]
        assert built["status"] == "rebalanced"
        assert built["rebalance_trigger"] == "mandate_saved"
        assert ledger.needs_build("a-1") is False

    @pytest.mark.asyncio
    async def test_kill_switch_keeps_a_saved_mandate_pending_until_it_is_released(
        self, tmp_path, make_panel
    ):
        ledger = QuantLedger(db_path=tmp_path / "cycle.db")
        _account(ledger, "a-1")
        ledger.set_kill_switch("a-1", active=True)
        panel = make_panel(end=QUIET_DAY)

        held = (await _run(ledger, _loader(panel), now=_at(panel)))["accounts"][0]

        assert held["status"] == "marked"
        assert held["reason"] == "kill_switch_active"
        assert held["rebalance_trigger"] == "mandate_saved"
        assert ledger.needs_build("a-1") is True

        ledger.set_kill_switch("a-1", active=False)
        released = (await _run(ledger, _loader(panel), now=_at(panel)))["accounts"][0]
        assert released["status"] == "rebalanced"
        assert released["rebalance_trigger"] == "mandate_saved"
        assert ledger.needs_build("a-1") is False

    @pytest.mark.asyncio
    async def test_failed_build_stays_pending_for_a_retry(self, tmp_path, make_panel, monkeypatch):
        ledger = QuantLedger(db_path=tmp_path / "cycle.db")
        _account(ledger, "a-1")
        panel = make_panel(end=QUIET_DAY)

        async def _blow_up(*args, **kwargs):
            raise RuntimeError("signal blew up")

        with monkeypatch.context() as patch:
            patch.setattr(daily_cycle, "_apply_rebalance", _blow_up)
            failed = (await _run(ledger, _loader(panel), now=_at(panel)))["accounts"][0]

        assert failed["status"] == "failed"
        assert failed["reason"] == "cycle_error"
        assert failed["error"] == "signal blew up"
        assert failed["rebalance_trigger"] == "mandate_saved"
        assert ledger.needs_build("a-1") is True

        retried = (await _run(ledger, _loader(panel), now=_at(panel)))["accounts"][0]
        assert retried["status"] == "rebalanced"
        assert retried["rebalance_trigger"] == "mandate_saved"
        assert ledger.needs_build("a-1") is False

    @pytest.mark.asyncio
    async def test_a_mandate_saved_during_the_build_stays_pending(
        self, tmp_path, make_panel, monkeypatch
    ):
        ledger = QuantLedger(db_path=tmp_path / "cycle.db")
        _account(ledger, "a-1")
        panel = make_panel(end=QUIET_DAY)
        real_apply = daily_cycle._apply_rebalance

        async def _apply_while_an_operator_saves(*args, **kwargs):
            outcome = await real_apply(*args, **kwargs)
            # A revised mandate is saved while the previous one is still being traded.
            ledger.set_mandate("a-1", replace(_MANDATE, strategies=("defensive",)))
            return outcome

        with monkeypatch.context() as patch:
            patch.setattr(daily_cycle, "_apply_rebalance", _apply_while_an_operator_saves)
            report = (await _run(ledger, _loader(panel), now=_at(panel)))["accounts"][0]

        assert report["status"] == "rebalanced"
        # The book follows the older mandate, so the newer one is still owed.
        assert ledger.needs_build("a-1") is True
        tomorrow = make_panel(end="2026-12-03")
        built = (await _run(ledger, _loader(tomorrow), now=_at(tomorrow)))["accounts"][0]
        assert built["status"] == "rebalanced"
        assert built["rebalance_trigger"] == "mandate_saved"
        assert ledger.needs_build("a-1") is False


class TestCycleState:
    @pytest.mark.asyncio
    async def test_state_tracks_runs_and_rejects_overlapping_cycles(self, tmp_path, make_panel):
        panel = make_panel(end=QUIET_DAY)
        ledger = QuantLedger(db_path=tmp_path / "cycle.db")
        _account(ledger, "a-1", built=True)
        gate = asyncio.Event()

        async def _slow_loader(**kwargs):
            await gate.wait()
            return panel, {"bars": panel.n_bars}

        state = PaperCycleState()
        first = asyncio.create_task(_run(ledger, _slow_loader, state=state, now=_at(panel)))
        for _ in range(50):
            if state.running:
                break
            await asyncio.sleep(0)
        assert state.running is True
        with pytest.raises(RuntimeError, match="already running"):
            await _run(ledger, _slow_loader, state=state, now=_at(panel))
        gate.set()
        await first

        assert state.running is False
        assert state.last_run_at == "2026-12-02T16:00:00"
        assert state.last_result["summary"]["marked"] == 1

        class _BrokenLedger:
            def list_mandated_account_ids(self, **kwargs):
                raise RuntimeError("db locked")

        with pytest.raises(RuntimeError, match="db locked"):
            await _run(_BrokenLedger(), _loader(panel), state=state, now=_at(panel))
        assert state.running is False
        assert state.last_result["error"] == "db locked"


class TestCycleCorporateActions:
    """Corporate actions reach the book before the rebalance plans and prices it."""

    @pytest.mark.asyncio
    async def test_split_is_applied_before_the_rebalance_prices_a_split_day_book(
        self, tmp_path, make_panel
    ):
        ledger = QuantLedger(db_path=tmp_path / "cycle.db")
        _account(ledger, "a-1", built=True)
        _seed_oms(ledger).rebalance_to_weights(
            "a-1", {"AAPL": 0.5}, {"AAPL": 100.0}, rebalance_id="seed", as_of="2026-11-30"
        )
        held = ledger.get_account("a-1").positions["AAPL"]
        assert held.shares >= 100

        async def _actions(symbols, **kwargs):
            assert list(symbols) == ["AAPL"]
            return {"AAPL": [CorporateActionEvent("AAPL", QUIET_DAY, "split", 2.0)]}

        report = (
            await _run(
                ledger,
                _loader(make_panel(end=QUIET_DAY)),
                actions_fetcher=_actions,
                now=_at(make_panel(end=QUIET_DAY)),
            )
        )["accounts"][0]

        assert report["status"] == "marked"
        assert report["corporate_actions"] == [
            {
                "symbol": "AAPL",
                "ex_date": QUIET_DAY,
                "action_type": "split",
                "value": 2.0,
                "share_delta": held.shares,
                "cash_delta": 0.0,
            }
        ]
        assert report["corporate_actions_unavailable"] is False
        after = ledger.get_account("a-1").positions["AAPL"]
        assert after.shares == 2 * held.shares
        assert after.avg_cost == pytest.approx(held.avg_cost / 2.0)

    @pytest.mark.asyncio
    async def test_a_failed_action_lookup_is_reported_and_never_blocks_the_cycle(
        self, tmp_path, make_panel
    ):
        ledger = QuantLedger(db_path=tmp_path / "cycle.db")
        _account(ledger, "a-1", built=True)
        _seed_oms(ledger).rebalance_to_weights(
            "a-1", {"AAPL": 0.5}, {"AAPL": 100.0}, rebalance_id="seed", as_of="2026-11-30"
        )

        async def _down(symbols, **kwargs):
            raise RuntimeError("corporate-action source down")

        report = (
            await _run(
                ledger,
                _loader(make_panel(end=QUIET_DAY)),
                actions_fetcher=_down,
                now=_at(make_panel(end=QUIET_DAY)),
            )
        )["accounts"][0]

        assert report["status"] == "marked"
        assert report["corporate_actions"] == []
        assert report["corporate_actions_unavailable"] is True
        assert "corporate-action source down" in report["error"]
        assert ledger.list_corporate_actions("a-1") == []

    @pytest.mark.asyncio
    async def test_no_lookup_happens_for_an_account_without_holdings(self, tmp_path, make_panel):
        ledger = QuantLedger(db_path=tmp_path / "cycle.db")
        _account(ledger, "a-1", built=True)
        calls: list[list[str]] = []

        async def _actions(symbols, **kwargs):
            calls.append(list(symbols))
            return {}

        report = (
            await _run(
                ledger,
                _loader(make_panel(end=QUIET_DAY)),
                actions_fetcher=_actions,
                now=_at(make_panel(end=QUIET_DAY)),
            )
        )["accounts"][0]

        assert report["corporate_actions"] == []
        assert report["corporate_actions_unavailable"] is False
        assert calls == []
