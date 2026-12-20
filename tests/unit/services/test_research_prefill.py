import json
from datetime import UTC, datetime

from app.services.research.prefill import prefill
from app.storage import database
from app.storage.database import AnalysisRecord


def test_prefill_uses_only_selected_symbol_and_deduplicates_counter(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "history.db")
    monkeypatch.setattr(database.Database, "_instance", None)
    monkeypatch.setattr(database, "_db_instance", None)
    result = {"decision_snapshot": {"decisions": {"AAA": {"action": "buy"}, "BBB": {"action": "hold"}}, "observed_at": "2026-01-01T00:00:00+00:00"}, "research_synthesis": {"per_symbol": {"AAA": {"debate": {"thesis": "thesis", "bear_points": [{"claim": "risk"}], "strongest_counter": "risk", "invalidation": "risk"}}}}}
    database.get_database().create_record(AnalysisRecord(thread_id="react-1", symbols='["AAA","BBB"]', result=json.dumps(result)))
    actual = prefill("react-1", "AAA", now=datetime(2026, 1, 2, tzinfo=UTC))
    assert actual["statement"] == "buy · thesis"
    assert actual["counter_evidence"] == ["risk"]
    assert actual["conditions"] == []
    assert prefill("react-1", "CCC", now=datetime(2026, 1, 2, tzinfo=UTC))["statement"] is None


def test_prefill_keeps_observation_periods_and_marks_price_unavailable(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "history.db")
    monkeypatch.setattr(database.Database, "_instance", None)
    monkeypatch.setattr(database, "_db_instance", None)
    result = {
        "decision_snapshot": {"decisions": {"AAA": {"action": "buy"}}},
        "market_data": {"AAA": {"current_price": 12.5, "currency": "USD"}},
        "report": {"sections": {"recommendations": {"horizons": {"AAA": {
            "1w": {"watch": ["watch weekly"]}, "3m": {"watch": ["watch quarterly"]}
        }}}}},
    }
    database.get_database().create_record(AnalysisRecord(thread_id="workflow-1", symbols='["AAA"]', result=json.dumps(result)))
    conditions = prefill("workflow-1", "AAA", now=datetime(2026, 1, 2, tzinfo=UTC))["conditions"]
    assert [c["target_period"] for c in conditions] == ["1w", "3m", "1w"]
    price = conditions[-1]
    assert (price["metric"], price["operator"], price["threshold"], price["unit"], price["availability"]) == ("price", ">", "12.5", "USD", "unavailable")
