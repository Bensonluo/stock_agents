import copy
from datetime import UTC, datetime, timedelta

from app.services.automation.materials import ProviderResult
from app.services.automation.model_port import ScriptedModel
from app.services.automation.runner import execute


class Store:
    def __init__(self):
        self.records = {}
        self.saved = {}

    def save(self, run):
        self.saved = copy.deepcopy(run)

    def evidence(self, run_id):
        return copy.deepcopy(self.records)

    def put_evidence(self, run_id, name, value):
        self.records[name] = copy.deepcopy(value)


def new_run():
    return {"id": "run", "budget": {"documents": 5, "model_calls": 3, "elapsed_seconds": 120}, "used": {"documents": 0, "model_calls": 0, "elapsed_seconds": 0}}


def test_retry_uses_saved_evidence_after_cancellation():
    store = Store()
    calls = []
    flag = [False]

    def fetch(ctx, evidence):
        calls.append("fetch")
        flag[0] = True
        return {"document": "source"}

    steps = [("fetch", fetch), ("output", lambda ctx, evidence: evidence["fetch"])]
    def clock():
        return datetime(2024, 1, 1, tzinfo=UTC)
    first = execute(new_run(), steps=steps, model=None, clock=clock, cancel_flag=lambda: flag[0], store=store)
    assert first["status"] == "cancelled"
    assert store.records == {"fetch": {"document": "source"}}
    flag[0] = False
    second = execute(copy.deepcopy(store.saved), steps=steps, model=None, clock=clock, cancel_flag=lambda: flag[0], store=store)
    assert second["status"] == "completed"
    assert calls == ["fetch"]


def test_document_and_model_budgets_stop_new_work():
    def clock():
        return datetime(2024, 1, 1, tzinfo=UTC)
    store = Store()
    run = new_run()
    steps = [("fetch", lambda ctx, evidence: ctx.documents(lambda: ProviderResult([{}] * 10, "available"))), ("extra", lambda ctx, evidence: ctx.documents(lambda: ProviderResult([{}], "available")))]
    result = execute(run, steps=steps, model=None, clock=clock, cancel_flag=lambda: False, store=store)
    assert result["stop_reason"] == "document_budget"
    assert result["used"]["documents"] == 5
    store = Store()
    steps = [(str(i), lambda ctx, evidence: ctx.complete("system", "user")) for i in range(4)]
    result = execute(new_run(), steps=steps, model=ScriptedModel(["a", "b", "c"]), clock=clock, cancel_flag=lambda: False, store=store)
    assert result["stop_reason"] == "model_budget"
    assert result["used"]["model_calls"] == 3


def test_model_timeout_keeps_fetched_evidence_and_reports_missing():
    class TimeoutModel:
        def complete(self, system, user):
            raise TimeoutError()

    store = Store()
    steps = [("fetch", lambda ctx, evidence: {"source": "fixed"}),
             ("model", lambda ctx, evidence: ctx.complete("system", "user"))]
    result = execute(new_run(), steps=steps, model=TimeoutModel(),
                     clock=lambda: datetime(2024, 1, 1, tzinfo=UTC),
                     cancel_flag=lambda: False, store=store)
    assert result["status"] == "timed_out"
    assert result["stop_reason"] == "timeout"
    assert result["used"]["model_calls"] == 1
    assert store.records["fetch"] == {"source": "fixed"}
    assert result["result"]["missing"] == ["model"]


def test_timeout_preserves_completed_evidence():
    start = datetime(2024, 1, 1, tzinfo=UTC)
    current = [start]
    store = Store()
    def fetch(ctx, evidence):
        current[0] += timedelta(seconds=120)
        return "source"
    result = execute(new_run(), steps=[("fetch", fetch), ("output", lambda ctx, evidence: "no")], model=None, clock=lambda: current[0], cancel_flag=lambda: False, store=store)
    assert result["status"] == "timed_out"
    assert store.records["fetch"] == "source"
    assert result["result"]["missing"] == ["output"]
