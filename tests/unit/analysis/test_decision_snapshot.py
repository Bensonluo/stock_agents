"""Stored report decisions must be replayed as the user saw them."""

from app.analysis.forecast_calibration import directional_claims
from app.analysis.ic import (
    conflicting_decision_symbols,
    decision_entries,
    decision_formula_version,
    decision_scores,
    displayed_decision_snapshot,
)
from app.services.ic_service import _decisions_fingerprint


def _report(symbol="A", action="buy", confidence=0.7):
    return {
        "sections": {
            "recommendations": {
                "by_symbol": {symbol: {"action": action, "confidence": confidence}}
            }
        }
    }


def test_report_only_react_can_replay_without_inventing_score():
    result = {"report": _report()}
    assert directional_claims(result) == {"A": ("buy", 0.7)}
    assert decision_scores(result) == {}
    snapshot = displayed_decision_snapshot(result, source="react", observed_at="2026-01-01T00:00:00+00:00")
    assert snapshot["formula_version"] is None
    assert snapshot["observed_at"] == "2026-01-01T00:00:00+00:00"
    assert decision_entries({"report": result["report"], "decision_snapshot": snapshot}) == decision_entries(result)


def test_conflicting_report_is_not_measured():
    result = {
        "report": _report(action="hold"),
        "decision": {"decisions": {"A": {"action": "buy", "confidence": 0.7, "score": 80}}},
    }
    assert decision_entries(result) == []
    assert displayed_decision_snapshot(result, source="pipeline", observed_at="now") is None
    assert _decisions_fingerprint(result, "2026-01-01") is None


def test_fingerprint_keys_on_claims_not_narration_or_empty_result():
    a = {"report": _report()}
    b = {"report": _report(symbol="B")}
    retry = {"report": _report()}
    retry["report"]["sections"]["recommendations"]["by_symbol"]["A"]["reasoning"] = "changed"
    assert _decisions_fingerprint(a, "2026-01-01") != _decisions_fingerprint(b, "2026-01-01")
    assert _decisions_fingerprint(a, "2026-01-01") == _decisions_fingerprint(retry, "2026-01-01")
    assert _decisions_fingerprint({}, "2026-01-01") is None


def test_snapshot_omits_raw_score_absent_from_report_but_retains_internal_ranking():
    result = {
        "report": _report(),
        "decision": {"formula_version": "v1", "decisions": {"A": {"action": "buy", "confidence": 0.7, "score": 80}}},
    }
    snapshot = displayed_decision_snapshot(result, source="pipeline", observed_at="now")
    assert snapshot["formula_version"] == "v1"
    assert "score" not in snapshot["decisions"]["A"]
    stored = {**result, "decision_snapshot": snapshot}
    assert "score" not in dict(decision_entries(stored))["A"]
    assert decision_scores(stored) == {"A": 80}


def test_missing_displayed_strength_is_not_filled_from_raw_decision():
    report = _report()
    report["sections"]["recommendations"]["by_symbol"]["A"]["confidence"] = None
    result = {
        "report": report,
        "decision": {"decisions": {"A": {"action": "buy", "confidence": 0.7, "score": 80}}},
    }
    snapshot = displayed_decision_snapshot(result, source="pipeline", observed_at="now")
    assert snapshot["decisions"]["A"]["confidence"] is None
    assert directional_claims({**result, "decision_snapshot": snapshot}) == {}


def test_legacy_list_deduplicates_symbols_and_rejects_disagreement():
    result = {"decisions": [
        {"symbol": "A", "action": "buy", "confidence": 0.7},
        {"symbol": "A", "action": "buy", "confidence": 0.7},
        {"symbol": "B", "action": "buy", "confidence": 0.8},
        {"symbol": "B", "action": "sell", "confidence": 0.8},
    ]}
    assert [symbol for symbol, _ in decision_entries(result)] == ["A"]
    assert conflicting_decision_symbols(result) == {"B"}
    assert directional_claims(result) == {"A": ("buy", 0.7)}


def test_malformed_decision_block_does_not_break_legacy_version_lookup():
    assert decision_formula_version({"decision": ["bad"], "formula_version": "v1"}) == "v1"
    assert decision_formula_version({"decision": "bad"}) is None
