import json

import app.storage.database as storage
from app.services.report_service import derive_recommendation
from scripts.acceptance.serve_report_samples import build_samples


def test_samples_survive_database_reopen_and_preserve_decision_states(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "history.db")
    monkeypatch.setattr(storage.Database, "_instance", None)
    monkeypatch.setattr(storage, "_db_instance", None)
    samples = build_samples()
    assert len(samples) == 14
    expected_provenance = {
        "no_quotes": ("pipeline_engine", "react_builder"),
        "all_empty": ("pipeline_engine", "react_builder: report-derived without decision block"),
        "neutral_hold": ("pipeline_engine", "react_builder"),
        "risk_limited": ("react_committee_gate", "react_committee_gate"),
        "real_zero": ("synthetic_override: confidence", "synthetic_override: confidence"),
        "missing_strength": ("synthetic_override: confidence", "synthetic_override: confidence"),
        "mixed": ("pipeline_engine", "react_builder"),
    }
    for sample in samples:
        expected = expected_provenance[sample.state][0 if sample.mode == "pipeline" else 1]
        assert sample.provenance == expected
    db = storage.get_database()
    for sample in samples:
        db.create_record(storage.AnalysisRecord(
            thread_id=sample.thread_id, symbols=json.dumps(["TEST"]), query="研究样例",
            status="completed", result=json.dumps(sample.payload, ensure_ascii=False),
        ))
    monkeypatch.setattr(storage.Database, "_instance", None)
    monkeypatch.setattr(storage, "_db_instance", None)
    reopened = storage.get_database()
    for sample in samples:
        record = reopened.get_record(sample.thread_id)
        assert record is not None
        payload = json.loads(record.result)
        assert payload == sample.payload
        report = payload["report"]
        rec = report["sections"]["recommendations"]["by_symbol"]["TEST"]
        if sample.state in {"all_empty", "no_quotes"}:
            assert rec["decision_status"] == "insufficient_data"
            assert rec.get("composite_score") is None
        elif sample.state == "risk_limited":
            assert rec["decision_status"] == "risk_limited"
            assert rec["position_size"] is None
        else:
            assert rec["decision_status"] == "assessed"
        if sample.state == "all_empty":
            assert rec["confidence"] == (0.0 if sample.mode == "pipeline" else None)
            fundamental = report["sections"]["fundamental_analysis"]
            assert fundamental["by_symbol"]["TEST"]["recommendation"] is None
            assert fundamental["overall_rating"] == "insufficient_data"
        if sample.state in {"all_empty", "no_quotes"}:
            assert "行情数据不可用" in report["executive_summary"]
        if sample.state == "no_quotes":
            assert rec["confidence"] == 0.0
        if sample.state == "missing_strength":
            assert rec["confidence"] is None
        if sample.state == "real_zero":
            assert rec["confidence"] == 0.0
            assert rec["action"] == "sell"
            if sample.mode == "pipeline":
                assert payload["decision"]["decisions"]["TEST"]["score"] == 0.0
        if sample.state == "mixed":
            other = report["sections"]["recommendations"]["by_symbol"]["OTHER"]
            assert other["decision_status"] == "insufficient_data"
            assert rec["action"] == "hold"
        if sample.mode == "pipeline" and sample.provenance == "pipeline_engine":
            raw = payload["decision"]["decisions"]["TEST"]
            expected = derive_recommendation(
                "TEST", payload["fundamental_analysis"]["TEST"],
                payload["technical_analysis"]["TEST"], {}, {},
            )
            assert raw["action"] == expected["action"]
            assert raw["score"] == expected["composite_score"]
            assert raw["confidence"] == expected["confidence"]
            assert raw["rationale"] == expected["reasoning"]
