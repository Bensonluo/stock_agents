import json
import sqlite3
import subprocess
import sys
from datetime import UTC, datetime

from app.services.automation.runner import execute
from app.storage.schema_automation import AUTOMATION_SCHEMA_SQL


class DiskStore:
    def __init__(self, path):
        self.path = path
        with sqlite3.connect(path) as db:
            db.execute("CREATE TABLE IF NOT EXISTS saved (key TEXT PRIMARY KEY, value TEXT)")

    def save(self, run):
        with sqlite3.connect(self.path) as db:
            db.execute("INSERT OR REPLACE INTO saved VALUES (?, ?)", ("run", json.dumps(run)))

    def evidence(self, run_id):
        with sqlite3.connect(self.path) as db:
            rows = db.execute("SELECT key,value FROM saved WHERE key LIKE 'e:%'").fetchall()
        return {key[2:]: json.loads(value) for key, value in rows}

    def put_evidence(self, run_id, name, payload):
        with sqlite3.connect(self.path) as db:
            db.execute("INSERT OR REPLACE INTO saved VALUES (?, ?)", ("e:" + name, json.dumps(payload)))


def test_restart_retry_and_stop_do_not_touch_unrelated_stores(tmp_path):
    protected = [tmp_path / name for name in ("paper.db", "research.db", "history.db")]
    for path in protected:
        with sqlite3.connect(path) as db:
            db.execute("CREATE TABLE entries (id INTEGER PRIMARY KEY, value TEXT)")
            db.execute("INSERT INTO entries VALUES (1, 'synthetic')")
    before = [path.read_bytes() for path in protected]
    store = DiskStore(tmp_path / "automation.db")
    run = {"id": "r", "used": {"documents": 0, "model_calls": 0, "elapsed_seconds": 0}}
    flag = [False]
    def fetch(ctx, evidence):
        flag[0] = True
        return {"source": "fixed"}
    steps = [("fetch", fetch), ("output", lambda ctx, evidence: evidence["fetch"])]
    clock = lambda: datetime(2024, 1, 1, tzinfo=UTC)  # noqa: E731
    execute(run, steps=steps, model=None, clock=clock, cancel_flag=lambda: flag[0], store=store)
    output = subprocess.check_output([sys.executable, "-c", "import json,sqlite3,sys; c=sqlite3.connect(sys.argv[1]); print(json.dumps({k:json.loads(v) for k,v in c.execute('select key,value from saved')}))", str(store.path)], text=True)
    reopened = json.loads(output)
    assert reopened["e:fetch"] == {"source": "fixed"}
    assert reopened["run"]["status"] == "cancelled"
    script = """
import json, sqlite3, sys
from datetime import UTC, datetime
from tests.unit.services.automation.test_restart import DiskStore
from app.services.automation.runner import execute
store = DiskStore(sys.argv[1])
with sqlite3.connect(sys.argv[1]) as db:
    run = json.loads(db.execute("SELECT value FROM saved WHERE key='run'").fetchone()[0])
def forbidden(ctx, evidence):
    raise AssertionError("retrieved again")
steps = [("fetch", forbidden), ("output", lambda ctx, evidence: evidence["fetch"])]
result = execute(run, steps=steps, model=None, clock=lambda: datetime(2024, 1, 1, tzinfo=UTC), cancel_flag=lambda: False, store=store)
print(result["status"])
"""
    resumed = subprocess.check_output([sys.executable, "-c", script, str(store.path)], text=True)
    assert resumed.strip() == "completed"
    elapsed = [datetime(2024, 1, 1, tzinfo=UTC)]
    def timeout_step(ctx, evidence):
        from datetime import timedelta
        elapsed[0] += timedelta(seconds=120)
        return "fetched"
    timeout_run = {"id": "timeout", "used": {"documents": 0, "model_calls": 0, "elapsed_seconds": 0}}
    timed = execute(timeout_run, steps=[("timeout_fetch", timeout_step)], model=None, clock=lambda: elapsed[0], cancel_flag=lambda: False, store=DiskStore(tmp_path / "timeout.db"))
    assert timed["status"] == "timed_out"
    assert [path.read_bytes() for path in protected] == before


def test_expired_dead_owner_is_swept_in_another_process(tmp_path):
    path = tmp_path / "automation.db"
    with sqlite3.connect(path) as conn:
        conn.executescript(AUTOMATION_SCHEMA_SQL)
    creator = """
import json, os, sqlite3, sys
with sqlite3.connect(sys.argv[1]) as db:
    db.execute('INSERT INTO research_automation_runs (id,workspace_id,kind,status,subject,budget,used,created_at,started_at,version,idempotency_key,request_body,owner_pid,owner_token,lease_until) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)', ('r','local','announcement_check','running','{}',json.dumps({'elapsed_seconds':120}),json.dumps({'documents':1,'model_calls':0,'elapsed_seconds':3}),'2024-01-01T00:00:00+00:00','2024-01-01T00:00:00+00:00',1,'k','{}',os.getpid(),'dead-owner','2024-01-01T00:02:00+00:00'))
    db.execute("INSERT INTO research_automation_evidence VALUES ('local','r','fetch',?)", (json.dumps({'document':'fixed'}),))
"""
    subprocess.check_call([sys.executable, "-c", creator, str(path)])
    sweeper = """
import asyncio, sqlite3, sys
from contextlib import contextmanager
from datetime import UTC, datetime
from app.api.routes import automation
@contextmanager
def transaction():
    with sqlite3.connect(sys.argv[1]) as conn:
        conn.row_factory = sqlite3.Row
        yield conn
automation.transaction = transaction
automation.now = lambda: datetime(2024, 1, 1, 0, 3, tzinfo=UTC)
async def start():
    async with automation.automation_lifespan(None):
        pass
asyncio.run(start())
"""
    subprocess.check_call([sys.executable, "-c", sweeper, str(path)])
    with sqlite3.connect(path) as conn:
        status, reason, used = conn.execute("SELECT status,stop_reason,used FROM research_automation_runs").fetchone()
        evidence = json.loads(conn.execute("SELECT payload FROM research_automation_evidence").fetchone()[0])
    assert (status, reason) == ("interrupted", "process_restarted")
    assert json.loads(used)["elapsed_seconds"] == 120
    assert json.loads(used)["documents"] == 1
    assert evidence == {"document": "fixed"}
