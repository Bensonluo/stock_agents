import sqlite3
from contextlib import contextmanager
from dataclasses import replace
from datetime import UTC, datetime

import pytest

from app.quant.backtest.walkforward_archive import export_panel_archive
from app.quant.plans.experiments import get_experiment, store_experiment
from app.services.automation import strategy_experiment
from app.services.automation.model_port import ScriptedModel
from app.services.automation.runner import execute
from app.services.automation.strategy_experiment import make_plan, propose_mapping
from app.storage.schema_plans import PLANS_SCHEMA_SQL
from tests.unit.quant.conftest import synthetic_panel


def test_unmapped_idea_is_qualitative_and_requires_confirmation():
    plan = make_plan("management quality and momentum", {"strategy": "cross_sectional", "param_sets": [{"selection_buffer": 0.1}]}, ["2024-01-01", "2024-12-31"], 100)
    assert plan["qualitative"] == ["management quality and momentum"]
    assert plan["param_sets"] == [{"selection_buffer": "0.1"}]


def test_duplicate_and_ninth_candidates_are_refused():
    with pytest.raises(ValueError, match="duplicate"):
        make_plan("idea", {"strategy": "cross_sectional", "param_sets": [{}, {}]}, ["a", "b"], 100)
    with pytest.raises(ValueError, match="9"):
        make_plan("idea", {"strategy": "cross_sectional", "param_sets": [{"selection_buffer": i / 10} for i in range(9)]}, ["a", "b"], 100)


class MemoryStore:
    workspace_id = "local"

    def __init__(self):
        self.items = {}

    def save(self, run):
        pass

    def evidence(self, run_id):
        return dict(self.items)

    def put_evidence(self, run_id, name, value):
        self.items[name] = value


def test_selection_never_reads_held_out_and_failed_candidate_is_retained(monkeypatch):
    panel = synthetic_panel(end="2026-01-30", n_bars=280)
    plan = make_plan("quality and momentum", {"strategy": "cross_sectional", "param_sets": [{"selection_buffer": 0.1}, {"selection_buffer": 0.2}, {"selection_buffer": 0.3}], "held_out_bars": 50}, ["a", "b"], panel.n_bars)
    subject = {"plan": plan, "experiment_id": "input"}
    calls = []

    def backtest(p, **kwargs):
        calls.append((p.dates[-1], kwargs["selection_buffer"]))
        if kwargs["selection_buffer"] == 0.3:
            raise RuntimeError("synthetic failure")
        return {"metrics": {"total_return": kwargs["selection_buffer"]}}

    @contextmanager
    def transaction():
        yield None

    monkeypatch.setattr(strategy_experiment, "archived_panel", lambda *args: panel)
    monkeypatch.setattr(strategy_experiment, "run_backtest_on_panel", backtest)
    monkeypatch.setattr(strategy_experiment, "transaction", transaction)
    monkeypatch.setattr(strategy_experiment, "store_experiment", lambda *a, **kw: {"id": "isolated"})
    store = MemoryStore()
    run = {"id": "r", "kind": "strategy_experiment", "subject": subject, "budget": {}, "result": None}
    result = execute(run, steps=strategy_experiment.experiment_steps(subject, "local"), model=None, clock=lambda: datetime(2026, 1, 1, tzinfo=UTC), cancel_flag=lambda: False, store=store)
    assert result["result"]["chosen"] == 1
    assert result["result"]["candidates"][2]["status"] == "failed"
    assert result["used"]["param_sets"] == 3
    assert result["used"]["parallel_reached"] == 1
    assert all(date == panel.dates[-51] for date, _ in calls[:3])
    assert calls[-1] == (panel.dates[-1], 0.2)
    altered = {}
    for field in ("open", "high", "low", "close"):
        frame = getattr(panel, field).copy()
        frame.iloc[-50:] *= 4
        altered[field] = frame
    panel = replace(panel, **altered)
    rerun = {"id": "changed", "kind": "strategy_experiment", "subject": subject, "budget": {}, "result": None}
    changed = execute(rerun, steps=strategy_experiment.experiment_steps(subject, "local"), model=None, clock=lambda: datetime(2026, 1, 1, tzinfo=UTC), cancel_flag=lambda: False, store=MemoryStore())
    assert changed["result"]["chosen"] == result["result"]["chosen"]


def test_cancel_after_first_candidate_reports_remaining(monkeypatch):
    panel = synthetic_panel(end="2026-01-30", n_bars=280)
    plan = make_plan("idea", {"strategy": "cross_sectional", "param_sets": [{"selection_buffer": 0.1}, {"selection_buffer": 0.2}]}, ["a", "b"], panel.n_bars)
    subject = {"plan": plan, "experiment_id": "input"}
    store = MemoryStore()
    monkeypatch.setattr(strategy_experiment, "archived_panel", lambda *args: panel)
    monkeypatch.setattr(strategy_experiment, "run_backtest_on_panel", lambda *a, **kw: {"metrics": {"total_return": 0.1}})
    monkeypatch.setattr(strategy_experiment, "persist_result", lambda *a: "isolated")
    run = {"id": "r", "kind": "strategy_experiment", "subject": subject, "budget": {}, "result": None}
    result = execute(run, steps=strategy_experiment.experiment_steps(subject, "local"), model=None, clock=lambda: datetime(2026, 1, 1, tzinfo=UTC), cancel_flag=lambda: "candidate:0" in store.items, store=store)
    assert result["status"] == "cancelled"
    assert len(result["result"]["candidates"]) == 1
    assert "candidate:1" in result["result"]["missing"]


def test_scripted_model_mapping_is_validated_before_display():
    model = ScriptedModel(['{"strategy":"cross_sectional","param_sets":[{"selection_buffer":0.2}]}'])
    proposal = propose_mapping("good management and momentum", model)
    plan = make_plan("good management and momentum", proposal, ["a", "b"], 100)
    assert plan["qualitative"] == ["good management and momentum"]
    unsafe = propose_mapping("idea", ScriptedModel(['{"strategy":"cross_sectional","param_sets":[{"script":"x"}]}']))
    with pytest.raises(ValueError, match="unsupported_parameter"):
        make_plan("idea", unsafe, ["a", "b"], 100)


def test_timeout_returns_missing_without_starting_candidates(monkeypatch):
    from datetime import timedelta

    plan = make_plan("idea", {"strategy": "cross_sectional", "param_sets": [{}], "seconds": 1}, ["a", "b"], 100)
    subject = {"plan": plan, "experiment_id": "input"}
    store = MemoryStore()
    monkeypatch.setattr(strategy_experiment, "persist_result", lambda *a: "isolated")
    times = iter([datetime(2026, 1, 1, tzinfo=UTC), datetime(2026, 1, 1, tzinfo=UTC) + timedelta(seconds=2), datetime(2026, 1, 1, tzinfo=UTC) + timedelta(seconds=2)])
    run = {"id": "r", "kind": "strategy_experiment", "subject": subject, "budget": {}, "result": None}
    result = execute(run, steps=strategy_experiment.experiment_steps(subject, "local"), model=None, clock=lambda: next(times), cancel_flag=lambda: False, store=store)
    assert result["status"] == "timed_out"
    assert result["used"]["param_sets"] == 0
    assert "candidate:0" in result["result"]["missing"]


def test_retry_reuses_completed_candidate(monkeypatch):
    panel = synthetic_panel(end="2026-01-30", n_bars=280)
    plan = make_plan("idea", {"strategy": "cross_sectional", "param_sets": [{"selection_buffer": 0.1}, {"selection_buffer": 0.2}]}, ["a", "b"], panel.n_bars)
    subject = {"plan": plan, "experiment_id": "input"}
    store = MemoryStore()
    monkeypatch.setattr(strategy_experiment, "archived_panel", lambda *args: panel)
    calls = []
    def backtest(p, **kwargs):
        calls.append(kwargs["selection_buffer"])
        return {"metrics": {"total_return": kwargs["selection_buffer"]}}
    monkeypatch.setattr(strategy_experiment, "run_backtest_on_panel", backtest)
    monkeypatch.setattr(strategy_experiment, "persist_result", lambda *a: "isolated")
    run = {"id": "r", "kind": "strategy_experiment", "subject": subject, "budget": {}, "result": None}
    steps = strategy_experiment.experiment_steps(subject, "local")
    def clock():
        return datetime(2026, 1, 1, tzinfo=UTC)
    execute(run, steps=steps, model=None, clock=clock, cancel_flag=lambda: "candidate:0" in store.items, store=store)
    result = execute(run, steps=steps, model=None, clock=clock, cancel_flag=lambda: False, store=store)
    assert result["status"] == "completed"
    assert calls == [0.1, 0.2, 0.2]
    assert result["used"]["param_sets"] == 2


def test_retry_does_not_repeat_interrupted_held_out_evaluation(monkeypatch):
    panel = synthetic_panel(end="2026-01-30", n_bars=280)
    plan = make_plan("idea", {"strategy": "cross_sectional", "param_sets": [{}]}, ["a", "b"], panel.n_bars)
    subject = {"plan": plan, "experiment_id": "input"}
    store = MemoryStore()
    store.items = {
        "candidate:0": {"index": 0, "params": {}, "status": "ok", "in_sample": {"total_return": "0.1"}},
        "held_out_attempt": {"status": "running"},
    }
    monkeypatch.setattr(strategy_experiment, "persist_result", lambda *a: "isolated")
    monkeypatch.setattr(strategy_experiment, "run_backtest_on_panel", lambda *a, **kw: pytest.fail("held-out repeated"))
    run = {"id": "r", "kind": "strategy_experiment", "subject": subject, "budget": {}, "used": {"documents": 0, "model_calls": 0, "elapsed_seconds": 0, "param_sets": 1, "parallel_reached": 1}, "result": None}
    result = execute(run, steps=strategy_experiment.experiment_steps(subject, "local"), model=None, clock=lambda: datetime(2026, 1, 1, tzinfo=UTC), cancel_flag=lambda: False, store=store)
    assert result["result"]["held_out"] == {"status": "unavailable", "reason": "held_out_interrupted"}


def test_archived_synthetic_panel_runs_and_only_isolated_experiment_store_changes(tmp_path, monkeypatch):
    panel = synthetic_panel(end="2026-01-30", n_bars=280)
    database = tmp_path / "research.db"
    with sqlite3.connect(database) as conn:
        conn.executescript(PLANS_SCHEMA_SQL)
        source = store_experiment(
            conn, "local", "fixed_combination", {},
            {"input_archive": export_panel_archive(panel, {}), "input_snapshot": {"symbols": list(panel.symbols)}},
            datetime(2026, 1, 1, tzinfo=UTC),
        )

    @contextmanager
    def transaction():
        with sqlite3.connect(database) as conn:
            yield conn

    monkeypatch.setattr(strategy_experiment, "transaction", transaction)
    unrelated = [tmp_path / name for name in ("signals.db", "ledger.db", "history.db")]
    for path in unrelated:
        with sqlite3.connect(path) as conn:
            conn.execute("CREATE TABLE records (value TEXT)")
            conn.execute("INSERT INTO records VALUES ('fixed input')")
    before = [path.read_bytes() for path in unrelated]
    plan = make_plan("momentum and governance", {"strategy": "mean_reversion", "param_sets": [{}], "held_out_bars": 56}, [str(panel.dates[0].date()), str(panel.dates[-1].date())], panel.n_bars)
    subject = {"experiment_id": source["id"], "plan": plan}
    store = MemoryStore()
    run = {"id": "archived", "kind": "strategy_experiment", "subject": subject, "budget": {}, "result": None}
    result = execute(run, steps=strategy_experiment.experiment_steps(subject, "local"), model=None, clock=lambda: datetime(2026, 1, 1, tzinfo=UTC), cancel_flag=lambda: False, store=store)
    assert result["status"] == "completed"
    assert result["result"]["candidates"][0]["status"] == "ok"
    assert result["result"]["held_out"]["status"] == "ok"
    with sqlite3.connect(database) as conn:
        saved = get_experiment(conn, "local", result["result"]["experiment_id"])
    assert saved["kind"] == "strategy_experiment"
    assert saved["results_summary"]["isolated"] is True
    assert [path.read_bytes() for path in unrelated] == before
