import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier

import pandas as pd
import pytest
from fastapi import HTTPException

from app.quant.backtest.walkforward_archive import export_panel_archive
from app.quant.backtest.walkforward_snapshot import panel_fingerprint
from app.quant.binding.binding import bind, list_bindings, set_paused
from app.quant.binding.preview import create_preview, effective_day
from app.quant.data.panel import MarketPanel
from app.quant.execution.ledger import QuantLedger
from app.quant.plans.experiments import store_experiment
from app.quant.plans.service import add_version, create_plan
from app.quant.service import run_backtest_on_panel
from app.storage.schema_binding import BINDING_SCHEMA_SQL
from app.storage.schema_plans import PLANS_SCHEMA_SQL
from tests.unit.quant.conftest import synthetic_panel

# A four-bar flat panel has no defined Sharpe and cannot verify a historical run.
PANEL = synthetic_panel(end="2026-01-30", n_bars=200, market="cn")
PANEL_US = synthetic_panel(end="2026-01-30", n_bars=200, market="us")

NOW = datetime(2026, 1, 1, tzinfo=UTC)


def setup_plan(tmp_path, archived=True, *, universe=None):
    conn = sqlite3.connect(tmp_path / "research.db")
    conn.executescript(PLANS_SCHEMA_SQL + BINDING_SCHEMA_SQL)
    snapshot = {"market": "cn", "panel_fingerprint": panel_fingerprint(PANEL)}
    result = {**run_backtest_on_panel(PANEL, strategy_ids=["defensive"]), "input_snapshot": snapshot}
    if archived:
        result["input_archive"] = export_panel_archive(PANEL, snapshot)
    selection = {"universe": universe} if universe else {"symbols": list(PANEL.symbols)}
    params = {**selection, "strategies": ["defensive"]}
    source = store_experiment(conn, "local", "fixed_combination", params, result, NOW)
    plan = create_plan(conn, "local", "plan", source["id"], None, "plan-key", NOW)
    return conn, plan


def request(plan, key="p", name="account"):
    return {"plan_id": plan["id"], "plan_version": 1, "idempotency_key": key,
            "account_template": {"name": name, "market": "cn", "initial_cash": 100000}}


def confirm(preview):
    return {"preview_id": preview["preview_id"], "idempotency_key": "bind-key",
            "confirmed": {"plan_version": 1, "recompute_experiment_id": preview["recompute"]["account_conditions"]["experiment_id"], "first_effective_day_unknown": "由下一次例行调仓决定"}}


def test_preview_recomputes_and_binding_is_atomic_and_idempotent(tmp_path):
    conn, plan = setup_plan(tmp_path)
    preview = create_preview(conn, "local", request(plan), NOW)
    assert len(preview["differences"]) == 5
    assert preview["recompute"]["same_input"]["status"] == "completed"
    assert not preview["recompute"]["blocking"]
    ledger = QuantLedger(tmp_path / "book.db")
    result = bind(conn, ledger, "local", confirm(preview), NOW)
    assert bind(conn, ledger, "local", confirm(preview), NOW) == result
    reopened = QuantLedger(tmp_path / "book.db")
    assert len(list_bindings(reopened, "local")) == 1
    assert reopened.get_mandate(result["account"]["account_id"]).cash_buffer_pct == 0.01


def test_preset_binding_can_join_daily_cycle_after_reload(tmp_path):
    universe = "cn_csi300_leaders"
    conn, plan = setup_plan(tmp_path, universe=universe)
    preview = create_preview(conn, "local", request(plan), NOW)
    assert not preview["recompute"]["blocking"]
    ledger = QuantLedger(tmp_path / "book.db")
    account_id = bind(conn, ledger, "local", confirm(preview), NOW)["account"]["account_id"]
    assert ledger.get_mandate(account_id).panel_key == (universe, (), "2y")
    # Existing preset bindings could persist an explicit null before the fix.
    with ledger._connect() as book:
        book.execute(
            "UPDATE quant_account_mandates SET config_json=json_set(config_json,'$.symbols',NULL) "
            "WHERE account_id=?", (account_id,),
        )
    reopened = QuantLedger(tmp_path / "book.db")
    assert reopened.get_mandate(account_id).panel_key == (universe, (), "2y")


def test_us_archived_plan_preview_and_binding(tmp_path):
    conn = sqlite3.connect(tmp_path / "research.db")
    conn.executescript(PLANS_SCHEMA_SQL + BINDING_SCHEMA_SQL)
    snapshot = {"market": "us", "panel_fingerprint": panel_fingerprint(PANEL_US)}
    params = {"symbols": list(PANEL_US.symbols), "strategies": ["defensive"]}
    source = store_experiment(
        conn, "local", "fixed_combination", params,
        {**run_backtest_on_panel(PANEL_US, strategy_ids=["defensive"]), "input_snapshot": snapshot,
         "input_archive": export_panel_archive(PANEL_US, snapshot)}, NOW,
    )
    plan = create_plan(conn, "local", "plan", source["id"], None, "plan-key", NOW)
    body = request(plan)
    body["account_template"]["market"] = "us"
    preview = create_preview(conn, "local", body, NOW)
    assert preview["recompute"]["same_input"]["status"] == "completed"
    assert preview["recompute"]["account_conditions"]["status"] == "completed"
    assert not preview["recompute"]["blocking"]
    assert preview["execution_rule_status"] == "verified_by_parity_suite"
    ledger = QuantLedger(tmp_path / "book.db")
    result = bind(conn, ledger, "local", confirm(preview), NOW)
    assert bind(conn, ledger, "local", confirm(preview), NOW) == result
    assert len(list_bindings(ledger, "local")) == 1
    assert ledger.get_account(result["account"]["account_id"]).market == "us"


def test_mandate_failure_rolls_back_account_and_pause_is_idempotent(tmp_path):
    conn, plan = setup_plan(tmp_path)
    preview = create_preview(conn, "local", request(plan), NOW)
    ledger = QuantLedger(tmp_path / "book.db")
    with ledger._connect() as book:
        book.execute("CREATE TRIGGER reject_mandate BEFORE INSERT ON quant_account_mandates BEGIN SELECT RAISE(ABORT, 'denied'); END")
    with pytest.raises(sqlite3.IntegrityError):
        bind(conn, ledger, "local", confirm(preview), NOW)
    with ledger._connect() as book:
        assert book.execute("SELECT count(*) FROM quant_accounts").fetchone()[0] == 0
        book.execute("DROP TRIGGER reject_mandate")
    result = bind(conn, ledger, "local", confirm(preview), NOW)
    binding_id = result["binding"]["id"]
    paused = set_paused(ledger, "local", binding_id, 1, True, "pause", NOW)
    assert set_paused(ledger, "local", binding_id, 1, True, "pause", NOW) == paused
    assert not ledger.get_mandate(result["account"]["account_id"]).enabled
    resumed = set_paused(ledger, "local", binding_id, 2, False, "resume", NOW)
    assert resumed["binding"]["status"] == "active"


def test_unarchived_and_changed_template_are_refused(tmp_path):
    conn, plan = setup_plan(tmp_path, archived=False)
    preview = create_preview(conn, "local", request(plan), NOW)
    assert preview["recompute"]["blocking"][0]["code"] == "data_version_unavailable"
    newer = create_preview(conn, "local", request(plan, "p2", "changed"), NOW + timedelta(seconds=1))
    with pytest.raises(HTTPException) as error:
        bind(conn, QuantLedger(tmp_path / "book.db"), "local", confirm(preview), NOW)
    assert error.value.detail == {"code": "preview_stale", "latest": newer}


def test_binding_never_trades_an_open_before_confirmation(tmp_path, monkeypatch):
    from app.quant.execution import daily_cycle

    conn, plan = setup_plan(tmp_path)
    day = PANEL.dates[-1].date()
    now = datetime(day.year, day.month, day.day, 8, tzinfo=UTC)
    preview = create_preview(conn, "local", request(plan), now)
    ledger = QuantLedger(tmp_path / "book.db")
    result = bind(conn, ledger, "local", confirm(preview), now)
    account_id = result["account"]["account_id"]
    mandate = ledger.get_mandate(account_id)
    monkeypatch.setattr(daily_cycle, "is_execution_day", lambda *_: True)
    assert daily_cycle._rebalance_trigger(ledger, account_id, mandate, PANEL) is None


def test_unsupported_market_blocks_without_touching_existing_account(tmp_path):
    conn, plan = setup_plan(tmp_path)
    body = request(plan)
    body["account_template"]["market"] = "hk"
    preview = create_preview(conn, "local", body, NOW)
    assert {"unsupported_market", "market_mismatch", "execution_rule_unverified"} <= {
        item["code"] for item in preview["recompute"]["blocking"]
    }
    ledger = QuantLedger(tmp_path / "book.db")
    ledger.create_account("existing", "existing", initial_cash=1000, market="us")
    with pytest.raises(HTTPException):
        bind(conn, ledger, "local", confirm(preview), NOW)
    assert ledger.get_account("existing").cash == 1000
    with ledger._connect() as book:
        assert book.execute("SELECT count(*) FROM quant_accounts").fetchone()[0] == 1


def test_preview_expires_without_creating_account(tmp_path):
    conn, plan = setup_plan(tmp_path)
    preview = create_preview(conn, "local", request(plan), NOW)
    ledger = QuantLedger(tmp_path / "book.db")
    with pytest.raises(HTTPException) as error:
        bind(conn, ledger, "local", confirm(preview), NOW + timedelta(minutes=31))
    assert error.value.detail["code"] == "preview_stale"
    with ledger._connect() as book:
        assert book.execute("SELECT count(*) FROM quant_accounts").fetchone()[0] == 0


def test_preview_crossing_market_midnight_rechecks_first_session(tmp_path):
    conn, plan = setup_plan(tmp_path)
    before = datetime(2026, 1, 5, 15, 55, tzinfo=UTC)
    after = before + timedelta(minutes=10)
    preview = create_preview(conn, "local", request(plan), before)
    assert preview["first_effective_trading_day"] == "2026-01-06"
    ledger = QuantLedger(tmp_path / "book.db")
    with pytest.raises(HTTPException) as error:
        bind(conn, ledger, "local", confirm(preview), after)
    assert error.value.status_code == 409 and error.value.detail["code"] == "preview_stale"
    assert ledger.list_accounts() == []
    updated = error.value.detail["latest"]
    assert updated["first_effective_trading_day"] == "2026-01-07"
    result = bind(conn, ledger, "local", confirm(updated), after)
    assert result["binding"]["first_effective_trading_day"] == "2026-01-07"


def test_walkforward_draft_has_no_fixed_run_and_cannot_bind(tmp_path):
    conn = sqlite3.connect(tmp_path / "research.db")
    conn.executescript(PLANS_SCHEMA_SQL + BINDING_SCHEMA_SQL)
    source = store_experiment(conn, "local", "walk_forward",
                              {"symbols": ["AAA"], "candidates": ["defensive"]},
                              {"oos_metrics": {"total_return": 0.5}}, NOW)
    plan = create_plan(conn, "local", "draft", source["id"], "defensive", "draft", NOW)
    with pytest.raises(HTTPException) as error:
        create_preview(conn, "local", request(plan), NOW)
    assert error.value.detail["code"] == "no_fixed_run"


def test_calendar_basis_is_explicit():
    day, basis = effective_day("us", None, datetime(2026, 11, 26, tzinfo=UTC))
    assert day == "2026-11-27" and basis == "exchange_calendar"
    # Shanghai on the Friday that has closed: Saturday is no session.
    day, basis = effective_day("cn", None, datetime(2026, 12, 18, 8, tzinfo=UTC))
    assert day == "2026-12-21" and basis == "exchange_calendar"
    # A market without an exchange calendar answers from the archived panel.
    day, basis = effective_day("hk", PANEL, datetime(2020, 1, 1, tzinfo=UTC))
    assert day is not None and basis == "archived_panel_sessions"
    # Shanghai holidays are recorded through 2026: a later day is unknown.
    assert effective_day("cn", None, datetime(2027, 1, 5, tzinfo=UTC)) == (
        None, "calendar_unverified"
    )


def test_a_day_beyond_the_recorded_holidays_is_unknown_even_when_the_panel_carries_it():
    dates = pd.to_datetime(["2027-01-01", "2027-01-02", "2027-01-04"])
    frame = pd.DataFrame(
        {key: [10.0, 10.0, 10.0] for key in ("open", "high", "low", "close", "volume")}, index=dates
    )
    panel = MarketPanel.from_symbol_frames({"600000": frame}, market="cn")
    # New Year's Day 2027 closed the exchange; no calendar here records it, so a
    # panel bar on that date is no evidence of a session, with a panel or without.
    new_year_eve = datetime(2026, 12, 31, 8, tzinfo=UTC)
    assert effective_day("cn", panel, new_year_eve) == (None, "calendar_unverified")
    assert effective_day("cn", None, new_year_eve) == (None, "calendar_unverified")
    # A day before the recorded range is unknown the same way.
    assert effective_day("cn", panel, datetime(1999, 12, 30, tzinfo=UTC)) == (
        None, "calendar_unverified"
    )
    # Inside the range the calendar decides; the panel's dates do not replace it.
    assert effective_day("cn", panel, datetime(2026, 12, 18, 8, tzinfo=UTC)) == (
        "2026-12-21", "exchange_calendar"
    )


@pytest.mark.parametrize("fault", [
    "missing", "sharpe", "total_return", "max_drawdown", "panel", "archive", "factor_rule",
])
def test_incomplete_or_divergent_evidence_cannot_create_a_mandate(tmp_path, fault):
    conn, plan = setup_plan(tmp_path)
    version = plan["versions"][0]
    experiment_id = version["experiment_id"]
    record = json.loads(conn.execute("SELECT payload FROM quant_experiments WHERE id=?",
                                     (experiment_id,)).fetchone()[0])
    if fault == "missing":
        del record["results_summary"]["sharpe"]
    elif fault == "panel":
        record["inputs"]["panel_fingerprint"] = "other-panel"
    elif fault == "archive":
        record["inputs"]["archive"]["base64"] = "corrupt"
    elif fault == "factor_rule":
        conn.execute("UPDATE quant_plan_versions SET params=? WHERE id=?",
                     (json.dumps({**version["params"], "factor_rule": "reversal_5d"}), version["id"]))
    else:
        record["results_summary"][fault] = str(float(record["results_summary"][fault]) + 0.00001)
    conn.execute("UPDATE quant_experiments SET payload=? WHERE id=?", (json.dumps(record), experiment_id))
    preview = create_preview(conn, "local", request(plan), NOW)
    assert preview["recompute"]["blocking"]
    assert preview["recompute"]["same_input"]["status"] == "unavailable"
    ledger = QuantLedger(tmp_path / "book.db")
    with pytest.raises(HTTPException):
        bind(conn, ledger, "local", confirm(preview), NOW)
    assert ledger.list_accounts() == []


def test_new_draft_invalidates_preview_while_original_binding_does_not_migrate(tmp_path):
    conn, plan = setup_plan(tmp_path)
    preview = create_preview(conn, "local", request(plan), NOW)
    conn.commit()
    add_version(conn, "local", plan["id"], 1, {**plan["versions"][0]["params"],
                                                "rebalance_freq": "weekly"}, NOW)
    ledger = QuantLedger(tmp_path / "book.db")
    with pytest.raises(HTTPException) as exc:
        bind(conn, ledger, "local", confirm(preview), NOW)
    assert exc.value.detail["code"] == "preview_stale"
    assert ledger.list_accounts() == []


def test_simultaneous_confirmations_of_one_preview_use_one_account(tmp_path):
    conn, plan = setup_plan(tmp_path)
    preview = create_preview(conn, "local", request(plan), NOW)
    conn.commit()
    ledger = QuantLedger(tmp_path / "book.db")
    gate = Barrier(2)

    def submit(key):
        with sqlite3.connect(tmp_path / "research.db") as reader:
            gate.wait(timeout=10)
            return bind(reader, ledger, "local", {**confirm(preview), "idempotency_key": key}, NOW)

    with ThreadPoolExecutor(max_workers=2) as pool:
        a, b = pool.map(submit, ["one", "two"])
    assert a == b
    with ledger._connect() as book:
        assert book.execute("SELECT COUNT(*) FROM quant_account_mandates").fetchone()[0] == 1
        assert book.execute("SELECT COUNT(*) FROM quant_accounts").fetchone()[0] == 1
