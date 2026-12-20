import json
import subprocess
import sys
from datetime import UTC, datetime

from app.config import settings
from app.services.research.records import create_watch
from app.storage import database


def test_saved_archive_survives_independent_process(tmp_path, monkeypatch):
    path = tmp_path / "history.db"
    monkeypatch.setattr(database, "DB_PATH", path)
    monkeypatch.setattr(database.Database, "_instance", None)
    monkeypatch.setattr(database, "_db_instance", None)
    monkeypatch.setattr(settings, "research_workspace_mode", "single")
    item = create_watch({"market": "US", "symbol": "ABC", "statement": "saved", "idempotency_key": "one"}, datetime(2026, 1, 1, tzinfo=UTC))
    script = """import json,sys
from pathlib import Path
from app.config import settings
from app.storage import database
from app.services.research.records import detail
database.DB_PATH=Path(sys.argv[1])
settings.research_workspace_mode='single'
print(json.dumps(detail(sys.argv[2]), ensure_ascii=False))
"""
    process = subprocess.run([sys.executable, "-c", script, str(path), item["watch_item"]["id"]], check=True, capture_output=True, text=True)
    assert json.loads(process.stdout)["thesis"]["statement"] == "saved"
