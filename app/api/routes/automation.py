"""Opt-in, workspace-scoped research automation."""

import json
import os
import threading
import uuid
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.api.dependencies import get_llm
from app.config import settings
from app.services.automation.materials import (
    UnavailableAnnouncementProvider,
    UnavailableMaterialsProvider,
)
from app.services.automation.model_port import LLMModel, ModelUnavailableError
from app.services.automation.runner import LIMITS, announcement_steps, counter_steps, execute
from app.services.automation.strategy_experiment import (
    archived_panel,
    describe_panel,
    experiment_steps,
    make_plan,
    propose_mapping,
)
from app.storage.research_store import encode, transaction, workspace


@asynccontextmanager
async def automation_lifespan(app):
    sweep_interrupted(now(), startup=True)
    yield


router = APIRouter(lifespan=automation_lifespan)
announcement_provider = UnavailableAnnouncementProvider()
materials_provider = UnavailableMaterialsProvider()
OWNER_TOKEN = uuid.uuid4().hex


def now():
    return datetime.now(UTC)


class RunInput(BaseModel):
    kind: Literal["announcement_check", "counter_research", "strategy_experiment"]
    subject: dict
    expected_version: int = Field(ge=0)
    idempotency_key: str = Field(min_length=1)
    retry_of: str | None = None
    background: bool = False


class ExperimentPlanInput(BaseModel):
    idea: str
    experiment_id: str
    structured: dict = Field(default_factory=dict)
    use_model: bool = False


@router.post("/automations/strategy-experiment/plan")
def plan_strategy_experiment(body: ExperimentPlanInput):
    ws = workspace(True)
    if not settings.research_automation_experiment_enabled:
        raise HTTPException(403, detail={"code": "feature_disabled"})
    try:
        panel = archived_panel(ws, body.experiment_id)
        mapping = (
            propose_mapping(body.idea, LLMModel(get_llm())) if body.use_model else body.structured
        )
        plan = make_plan(
            body.idea,
            mapping,
            [str(panel.dates[0].date()), str(panel.dates[-1].date())],
            panel.n_bars,
        )
    except ModelUnavailableError as exc:
        raise HTTPException(503, detail={"code": "model_unavailable"}) from exc
    except (ValueError, KeyError, TypeError) as exc:
        raise HTTPException(422, detail={"code": str(exc)}) from exc
    plan["source_experiment_id"] = body.experiment_id
    return describe_panel(plan, panel)


class CancelInput(BaseModel):
    expected_version: int = Field(ge=1)
    idempotency_key: str = Field(min_length=1)


class Store:
    def __init__(self, workspace_id):
        self.workspace_id = workspace_id

    def get(self, run_id):
        with transaction() as conn:
            row = conn.execute(
                "SELECT * FROM research_automation_runs WHERE id=? AND workspace_id=?",
                (run_id, self.workspace_id),
            ).fetchone()
            if row is None:
                raise HTTPException(404, detail="Not found")
            result = dict(row)
        for key in ("subject", "budget", "used", "result"):
            if result[key] is not None:
                result[key] = json.loads(result[key])
        for key in (
            "workspace_id",
            "request_body",
            "idempotency_key",
            "cancel_requested",
            "owner_pid",
            "owner_token",
            "lease_until",
        ):
            result.pop(key)
        result["evidence"] = self.evidence(run_id)
        return result

    def evidence(self, run_id):
        with transaction() as conn:
            rows = conn.execute(
                "SELECT step,payload FROM research_automation_evidence WHERE run_id=? AND workspace_id=? AND step NOT LIKE 'cancel:%' AND step NOT LIKE 'retry:%' AND step NOT LIKE 'create:%'",
                (run_id, self.workspace_id),
            ).fetchall()
        return {row["step"]: json.loads(row["payload"]) for row in rows}

    def put_evidence(self, run_id, name, payload):
        with transaction() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO research_automation_evidence VALUES (?,?,?,?)",
                (self.workspace_id, run_id, name, encode(payload)),
            )

    def save(self, run):
        with transaction() as conn:
            running = run["status"] == "running"
            if run["status"] == "completed" and run["kind"] != "strategy_experiment":
                row = conn.execute(
                    "SELECT cancel_requested FROM research_automation_runs WHERE id=? AND workspace_id=?",
                    (run["id"], self.workspace_id),
                ).fetchone()
                if row and row[0]:
                    run.update(
                        status="cancelled", stop_reason="cancelled", result={"missing": ["output"]}
                    )
                    conn.execute(
                        "DELETE FROM research_automation_evidence WHERE run_id=? AND workspace_id=? AND step='output'",
                        (run["id"], self.workspace_id),
                    )
            lease = (now() + timedelta(seconds=120)).isoformat() if running else None
            conn.execute(
                "UPDATE research_automation_runs SET status=?,budget=?,used=?,result=?,stop_reason=?,started_at=?,finished_at=?,owner_pid=?,owner_token=?,lease_until=? WHERE id=? AND workspace_id=?",
                (
                    run["status"],
                    encode(run["budget"]),
                    encode(run["used"]),
                    encode(run["result"]) if run.get("result") is not None else None,
                    run.get("stop_reason"),
                    run.get("started_at"),
                    run.get("finished_at"),
                    os.getpid() if running else None,
                    OWNER_TOKEN if running else None,
                    lease,
                    run["id"],
                    self.workspace_id,
                ),
            )

    def cancelled(self, run_id):
        with transaction() as conn:
            row = conn.execute(
                "SELECT cancel_requested FROM research_automation_runs WHERE id=? AND workspace_id=?",
                (run_id, self.workspace_id),
            ).fetchone()
        return bool(row[0])


def load_thesis(thesis_id, ws):
    with transaction() as conn:
        row = conn.execute(
            "SELECT * FROM research_thesis_versions WHERE id=? AND workspace_id=?", (thesis_id, ws)
        ).fetchone()
        if row is None:
            raise ValueError("thesis_not_found")
        thesis = {"statement": row["statement"], "created_at": row["created_at"]}
        if "watch_item_id" in row.keys():
            watch = conn.execute(
                "SELECT symbol FROM research_watch_items WHERE id=? AND workspace_id=?",
                (row["watch_item_id"], ws),
            ).fetchone()
            if watch:
                thesis["symbol"] = watch[0]
        return thesis


@router.post("/automations")
def create_run(body: RunInput):
    ws = workspace(True)
    enabled = {
        "announcement_check": settings.research_automation_announcement_enabled,
        "counter_research": settings.research_automation_counter_enabled,
        "strategy_experiment": settings.research_automation_experiment_enabled,
    }[body.kind]
    if not enabled:
        raise HTTPException(403, detail={"code": "feature_disabled"})
    sweep_interrupted(now())
    if body.kind == "strategy_experiment":
        subject = body.subject
        if subject.get("confirmed") is not True or subject.get("qualitative_confirmed") is not True:
            raise HTTPException(422, detail={"code": "confirmation_required"})
        try:
            plan = subject["plan"]
            panel = archived_panel(ws, subject["experiment_id"])
            structured = {
                key: plan[key]
                for key in ("strategy", "param_sets", "parallel", "rebalance_freq", "impact_coeff")
            }
            structured.update(
                {
                    "seconds": plan["budget"]["seconds"],
                    "held_out_bars": plan["held_out_segment"]["bars"],
                }
            )
            expected = make_plan(
                plan["idea"],
                structured,
                [str(panel.dates[0].date()), str(panel.dates[-1].date())],
                panel.n_bars,
            )
            expected = describe_panel(expected, panel)
            expected["source_experiment_id"] = subject["experiment_id"]
            if plan != expected:
                raise ValueError("plan_changed")
        except (ValueError, KeyError, TypeError) as exc:
            raise HTTPException(422, detail={"code": str(exc)}) from exc
    # Keep replay keys compatible with the original synchronous client.
    request = encode(
        body.model_dump(mode="json", exclude=set() if body.background else {"background"})
    )
    if body.retry_of:
        return retry_run(body, ws, request)
    with transaction() as conn:
        previous = conn.execute(
            "SELECT id,request_body FROM research_automation_runs WHERE workspace_id=? AND idempotency_key=?",
            (ws, body.idempotency_key),
        ).fetchone()
        if previous:
            if previous["request_body"] != request:
                raise HTTPException(409, detail={"code": "idempotency_key_reused"})
            existing = previous["id"]
        else:
            if body.expected_version != 0:
                raise HTTPException(409, detail={"code": "stale_version", "latest_version": 0})
            if body.kind == "counter_research" and not body.subject.get("thesis_id"):
                raise HTTPException(422, detail={"code": "thesis_required"})
            if body.kind == "announcement_check" and not all(
                body.subject.get(k) for k in ("symbol", "period", "field")
            ):
                raise HTTPException(422, detail={"code": "announcement_parameters_required"})
            if body.background:
                check_capacity(conn, ws)
            existing = None
            run_id = uuid.uuid4().hex
            conn.execute(
                "INSERT INTO research_automation_runs (id,workspace_id,kind,status,subject,budget,used,created_at,version,idempotency_key,request_body) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (
                    run_id,
                    ws,
                    body.kind,
                    "queued",
                    encode(body.subject),
                    encode(LIMITS),
                    encode({"documents": 0, "model_calls": 0, "elapsed_seconds": 0}),
                    now().isoformat(),
                    1,
                    body.idempotency_key,
                    request,
                ),
            )
            assign_worker(conn, run_id, ws)
    store = Store(ws)
    if existing:
        with transaction() as conn:
            saved = conn.execute(
                "SELECT payload FROM research_automation_evidence WHERE workspace_id=? AND run_id=? AND step='create:response'",
                (ws, existing),
            ).fetchone()
        if saved:
            return json.loads(saved["payload"])
        current = store.get(existing)
        if (
            current["status"] in ("queued", "running")
            and body.kind != "strategy_experiment"
            and not body.background
        ):
            raise HTTPException(409, detail={"code": "creation_in_progress"})
        return current
    response = dispatch(
        store, body, run_id, asynchronous=body.background or body.kind == "strategy_experiment"
    )
    if body.kind == "strategy_experiment":
        return response
    store.put_evidence(run_id, "create:response", response)
    return response


def assign_worker(conn, run_id, ws):
    deadline = (now() + timedelta(seconds=120)).isoformat()
    conn.execute(
        """UPDATE research_automation_runs SET owner_pid=?,owner_token=?,lease_until=?
                    WHERE id=? AND workspace_id=? AND status='queued'""",
        (os.getpid(), OWNER_TOKEN, deadline, run_id, ws),
    )


def check_capacity(conn, ws):
    count = conn.execute(
        "SELECT COUNT(*) FROM research_automation_runs WHERE workspace_id=? AND status IN ('queued','running')",
        (ws,),
    ).fetchone()[0]
    if count >= 4:
        raise HTTPException(429, detail={"code": "too_many_runs"})


def dispatch(store, body, run_id, *, asynchronous):
    ws = store.workspace_id
    run = store.get(run_id)
    steps = (
        experiment_steps(body.subject, ws)
        if body.kind == "strategy_experiment"
        else announcement_steps(body.subject, announcement_provider)
        if body.kind == "announcement_check"
        else counter_steps(
            body.subject, materials_provider, lambda thesis_id: load_thesis(thesis_id, ws)
        )
    )
    try:
        model = LLMModel(get_llm()) if body.kind == "counter_research" else None
    except Exception:
        model = LLMModel(None)
    kwargs = dict(
        steps=steps,
        model=model,
        clock=now,
        cancel_flag=lambda: store.cancelled(run_id),
        store=store,
    )
    if asynchronous:
        # The acknowledgement is an immutable snapshot even when execution finishes immediately.
        threading.Thread(
            target=execute, args=(store.get(run_id),), kwargs=kwargs, daemon=True
        ).start()
        return run
    execute(run, **kwargs)
    return store.get(run_id)


def process_alive(pid):
    if pid is None:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def sweep_interrupted(at, *, startup=False):
    """Recover expired runs whose local owning process no longer exists."""
    stamp = at.astimezone(UTC).isoformat()
    with transaction() as conn:
        columns = {
            row["name"] for row in conn.execute("PRAGMA table_info(research_automation_runs)")
        }
        for name, kind in (
            ("owner_pid", "INTEGER"),
            ("owner_token", "TEXT"),
            ("lease_until", "TEXT"),
        ):
            if name not in columns:
                conn.execute(f"ALTER TABLE research_automation_runs ADD COLUMN {name} {kind}")
        # A restart may occur between the durable enqueue and starting the worker.
        conn.execute(
            """UPDATE research_automation_runs SET status='interrupted',stop_reason='process_restarted',
            finished_at=?,version=version+1 WHERE status='queued' AND datetime(coalesce(lease_until,datetime(created_at,'+120 seconds')))<=datetime(?)""",
            (stamp, stamp),
        )
        rows = conn.execute(
            "SELECT id,workspace_id,owner_pid,owner_token,started_at,used,budget FROM research_automation_runs WHERE status IN ('running','queued') AND (lease_until<=? OR ?)",
            (stamp, startup),
        ).fetchall()
        for row in rows:
            if process_alive(row["owner_pid"]):
                continue
            used = json.loads(row["used"])
            budget = json.loads(row["budget"])
            elapsed = (
                max(0, (at - datetime.fromisoformat(row["started_at"])).total_seconds())
                if row["started_at"]
                else 0
            )
            used["elapsed_seconds"] = min(
                budget["elapsed_seconds"], used["elapsed_seconds"] + elapsed
            )
            conn.execute(
                "UPDATE research_automation_runs SET status='interrupted',stop_reason='process_restarted',finished_at=?,used=?,owner_pid=NULL,owner_token=NULL,lease_until=NULL,version=version+1 WHERE id=? AND workspace_id=? AND status IN ('running','queued') AND owner_token IS ?",
                (stamp, encode(used), row["id"], row["workspace_id"], row["owner_token"]),
            )


def retry_run(body, ws, request):
    store = Store(ws)
    run_id = body.retry_of
    key = "retry:" + body.idempotency_key
    with transaction() as conn:
        previous = conn.execute(
            "SELECT payload FROM research_automation_evidence WHERE workspace_id=? AND run_id=? AND step=?",
            (ws, run_id, key),
        ).fetchone()
        if previous:
            replay = json.loads(previous[0])
            if replay["request"] != request:
                raise HTTPException(409, detail={"code": "idempotency_key_reused"})
            if "response" in replay:
                return replay["response"]
            raise HTTPException(409, detail={"code": "retry_in_progress"})
        row = conn.execute(
            "SELECT kind,subject,status,version,owner_pid,started_at,used FROM research_automation_runs WHERE id=? AND workspace_id=?",
            (run_id, ws),
        ).fetchone()
        if row is None:
            raise HTTPException(404, detail="Not found")
        if row["version"] != body.expected_version:
            raise HTTPException(
                409, detail={"code": "stale_version", "latest_version": row["version"]}
            )
        if row["kind"] != body.kind or row["subject"] != encode(body.subject):
            raise HTTPException(409, detail={"code": "retry_subject_changed"})
        used = json.loads(row["used"])
        if row["status"] == "running":
            if process_alive(row["owner_pid"]):
                raise HTTPException(409, detail={"code": "run_not_retryable"})
            if row["started_at"]:
                used["elapsed_seconds"] += max(
                    0, (now() - datetime.fromisoformat(row["started_at"])).total_seconds()
                )
        elif row["status"] not in ("failed", "cancelled", "timed_out", "interrupted"):
            raise HTTPException(409, detail={"code": "run_not_retryable"})
        if body.background:
            check_capacity(conn, ws)
        conn.execute(
            "INSERT INTO research_automation_evidence VALUES (?,?,?,?)",
            (ws, run_id, key, encode({"request": request})),
        )
        conn.execute(
            "UPDATE research_automation_runs SET status='queued',cancel_requested=0,stop_reason=NULL,started_at=NULL,finished_at=NULL,result=NULL,owner_pid=NULL,owner_token=NULL,lease_until=NULL,used=?,version=version+1 WHERE id=? AND workspace_id=?",
            (encode(used), run_id, ws),
        )
        assign_worker(conn, run_id, ws)
    response = dispatch(store, body, run_id, asynchronous=body.background)
    with transaction() as conn:
        conn.execute(
            "UPDATE research_automation_evidence SET payload=? WHERE workspace_id=? AND run_id=? AND step=?",
            (encode({"request": request, "response": response}), ws, run_id, key),
        )
    return response


@router.get("/automations/{run_id}")
def get_run(run_id: str):
    ws = workspace()
    if ws is None:
        raise HTTPException(404, detail="Not found")
    result = Store(ws).get(run_id)
    if result["status"] in ("running", "queued"):
        with transaction() as conn:
            owner = conn.execute(
                "SELECT owner_pid FROM research_automation_runs WHERE id=? AND workspace_id=?",
                (run_id, ws),
            ).fetchone()
        if owner and not process_alive(owner[0]):
            sweep_interrupted(now(), startup=True)
            result = Store(ws).get(run_id)
    elapsed = result["used"]["elapsed_seconds"]
    if result["status"] == "running" and result["started_at"]:
        elapsed += max(0, (now() - datetime.fromisoformat(result["started_at"])).total_seconds())
    result["elapsed_seconds"] = elapsed
    return result


@router.post("/automations/{run_id}/cancel")
def cancel_run(run_id: str, body: CancelInput):
    ws = workspace(True)
    store = Store(ws)
    with transaction() as conn:
        row = conn.execute(
            "SELECT version,status FROM research_automation_runs WHERE id=? AND workspace_id=?",
            (run_id, ws),
        ).fetchone()
        if row is None:
            raise HTTPException(404, detail="Not found")
        key = "cancel:" + body.idempotency_key
        previous = conn.execute(
            "SELECT payload FROM research_automation_evidence WHERE workspace_id=? AND run_id=? AND step=?",
            (ws, run_id, key),
        ).fetchone()
        request = encode(body.model_dump(mode="json"))
        if previous:
            replay = json.loads(previous[0])
            if replay["request"] != request:
                raise HTTPException(409, detail={"code": "idempotency_key_reused"})
            if "response" in replay:
                return replay["response"]
        else:
            if row["version"] != body.expected_version:
                raise HTTPException(
                    409, detail={"code": "stale_version", "latest_version": row["version"]}
                )
            conn.execute(
                "INSERT INTO research_automation_evidence VALUES (?,?,?,?)",
                (ws, run_id, key, encode({"request": request})),
            )
            if row["status"] in ("queued", "running"):
                conn.execute(
                    "UPDATE research_automation_runs SET cancel_requested=1,version=version+1 WHERE id=? AND workspace_id=?",
                    (run_id, ws),
                )
    response = store.get(run_id)
    with transaction() as conn:
        conn.execute(
            "UPDATE research_automation_evidence SET payload=? WHERE workspace_id=? AND run_id=? AND step=?",
            (encode({"request": request, "response": response}), ws, run_id, key),
        )
    return response
