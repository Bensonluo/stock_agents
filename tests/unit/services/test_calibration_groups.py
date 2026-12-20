"""Legacy history diagnostics are partitioned before producing statistics."""

import json

import pandas as pd
import pytest

from app.services.ic_service import evaluate_calibration_groups, evaluate_confidence_calibration
from app.storage.database import AnalysisRecord


def _record(thread_id, result, created):
    return AnalysisRecord(
        thread_id=thread_id, status="completed", created_at=created,
        result=json.dumps(result),
    )


@pytest.mark.asyncio
async def test_negated_unknown_actions_are_excluded_and_counted_separately_from_hold():
    dates = [day.strftime("%Y-%m-%d") for day in pd.bdate_range("2026-01-01", periods=30)]
    async def fetch(_):
        return {"dates": dates, "close": [100 + i for i in range(30)]}
    result = {"decisions": {
        "A": {"action": "do_not_buy", "confidence": 0.8},
        "B": {"action": "not_sell", "confidence": 0.8},
        "C": {"action": "hold", "confidence": 0.8},
        "D": {"action": "moderate_sell", "confidence": 0.8},
    }}
    out = await evaluate_confidence_calibration(records=[_record("legacy", result, dates[0])], fetch_history=fetch)
    assert out["predictions"] == 1
    assert out["claim_counts"]["unknown_action"] == 2
    assert out["claim_counts"]["no_directional_action"] == 1
    assert out["claim_counts"]["evaluated"] == 1
    only_unknown = {"decisions": {"A": result["decisions"]["A"]}}
    out = await evaluate_confidence_calibration(records=[_record("unknown", only_unknown, dates[0])], fetch_history=fetch)
    assert out["runs_skipped_reasons"]["unknown_action"] == 1


@pytest.mark.asyncio
async def test_legacy_duplicate_symbols_have_single_claim_or_explicit_conflict():
    dates = [day.strftime("%Y-%m-%d") for day in pd.bdate_range("2026-01-01", periods=30)]

    async def fetch(_):
        return {"dates": dates, "close": [100 + i for i in range(30)]}

    result = {"decisions": [
        {"symbol": "A", "action": "buy", "confidence": 0.8},
        {"symbol": "A", "action": "buy", "confidence": 0.8},
        {"symbol": "B", "action": "buy", "confidence": 0.7},
        {"symbol": "B", "action": "sell", "confidence": 0.7},
    ]}
    group, = (await evaluate_calibration_groups(
        records=[_record("old", result, dates[0])], fetch_history=fetch
    ))["groups"]
    assert group["predictions"] == 1
    assert group["claim_counts"]["examined"] == 2
    assert group["claim_counts"]["evaluated"] == 1
    assert group["claim_counts"]["conflicting_decision"] == 1


@pytest.mark.asyncio
async def test_separate_path_version_and_explain_record_counts():
    dates = [day.strftime("%Y-%m-%d") for day in pd.bdate_range("2026-01-01", periods=30)]
    calls = []

    async def fetch(symbol):
        calls.append(symbol)
        return {"dates": dates, "close": [100 + i for i in range(30)]}

    def snap(source, version, action="buy"):
        return {"decision_snapshot": {
            "source": source, "formula_version": version,
            "decisions": {"A": {"action": action, "confidence": 0.8}},
        }}

    records = [
        _record("react-1", snap("react", "v1"), dates[0]),
        _record("react-2", snap("react", "v1"), dates[0]),
        _record("react-3", snap("react", "v2"), dates[0]),
        _record("pipe-1", snap("pipeline", "v1"), dates[0]),
        _record("react-legacy", {"report": {"sections": {"recommendations": {
            "by_symbol": {"A": {"action": "buy", "confidence": 0.8}}
        }}}}, dates[0]),
        _record("react-pending", snap("react", "v1"), dates[-1]),
        _record("react-hold", snap("react", "v1", "hold"), dates[0]),
    ]
    result = await evaluate_calibration_groups(records=records, fetch_history=fetch)
    groups = {(g["source"], g["formula_version"]): g for g in result["groups"]}
    assert result["method"] == "legacy_calibration_by_source_and_formula"
    assert result["records_examined"] == 7
    assert groups[("react", "v1")]["records_examined"] == 4
    assert groups[("react", "v1")]["runs_evaluated"] == 1
    assert groups[("react", "v1")]["runs_duplicate"] == 1
    assert groups[("react", "v1")]["runs_pending_maturity"] == 1
    assert groups[("react", "v1")]["runs_skipped"] == 1
    assert groups[("react", "v1")]["runs_skipped_reasons"]["no_directional_action"] == 1
    assert groups[("react", None)]["formula_version_known"] is False
    assert groups[("react", "v2")]["runs_evaluated"] == 1
    assert groups[("pipeline", "v1")]["runs_evaluated"] == 1
    assert groups[("react", "v1")]["exclusion_notes"]["runs_skipped"]
    assert calls == ["A"]


@pytest.mark.asyncio
async def test_unrecognized_and_malformed_results_are_explicitly_unknown():
    async def fetch(_):
        raise AssertionError("no claims to fetch")

    records = [_record("old", {"decisions": {}}, "2026-01-01"),
               AnalysisRecord(thread_id="bad", result="{")]
    result = await evaluate_calibration_groups(records=records, fetch_history=fetch)
    assert len(result["groups"]) == 1
    group = result["groups"][0]
    assert group["source"] == "unknown"
    assert group["formula_version"] is None
    assert group["runs_skipped"] == 2
    assert group["predictions"] == 0
    assert group["runs_skipped_reasons"]["malformed_result"] == 1
    assert group["runs_skipped_reasons"]["missing_or_conflicting_decisions"] == 1
    assert sum(group["runs_skipped_reasons"].values()) == group["runs_skipped"]


@pytest.mark.asyncio
async def test_missing_strength_date_and_prices_are_distinct_exclusions():
    async def fetch(_):
        return None

    def report(action, strength):
        return {"report": {"sections": {"recommendations": {
            "by_symbol": {"A": {"action": action, "confidence": strength}}
        }}}}

    records = [
        _record("react-1", report("buy", None), "2026-01-01"),
        _record("react-2", report("buy", 0.8), ""),
        _record("react-3", report("buy", 0.8), "2026-01-01"),
    ]
    result = await evaluate_calibration_groups(records=records, fetch_history=fetch)
    group = result["groups"][0]
    reasons = group["runs_skipped_reasons"]
    assert reasons["missing_or_invalid_strength"] == 1
    assert reasons["missing_record_date"] == 1
    assert reasons["missing_or_unusable_price_history"] == 1
    assert sum(reasons.values()) == group["records_examined"] == group["runs_skipped"]


@pytest.mark.asyncio
async def test_partial_maturity_duplicate_and_claim_exclusions_reconcile():
    dates = [day.strftime("%Y-%m-%d") for day in pd.bdate_range("2026-01-01", periods=30)]

    async def fetch(symbol):
        if symbol == "C":
            return None
        length = 10 if symbol == "B" else 30
        return {"dates": dates[:length], "close": [100 + i for i in range(length)]}

    result = {"report": {"sections": {"recommendations": {"by_symbol": {
        "A": {"action": "buy", "confidence": 0.8},
        "B": {"action": "buy", "confidence": 0.8},
        "C": {"action": "buy", "confidence": 0.8},
        "D": {"action": "hold", "confidence": 0.5},
        "E": {"action": "buy", "confidence": None},
    }}}}}
    records = [_record("react-1", result, dates[0]), _record("react-2", result, dates[0])]
    payload = await evaluate_calibration_groups(records=records, fetch_history=fetch)
    group = payload["groups"][0]
    assert group["records_examined"] == 2
    assert group["runs_evaluated"] == 1
    assert group["runs_pending_maturity"] == 0
    assert group["runs_skipped"] == 0
    assert group["runs_duplicate"] == 1
    assert group["claim_counts"] == {
        "examined": 10,
        "evaluated": 1,
        "pending_maturity": 1,
        "no_directional_action": 2,
        "unknown_action": 0,
        "missing_or_invalid_strength": 2,
        "invalid_composite_score": 0,
        "missing_record_date": 0,
        "duplicate_record": 3,
        "duplicate_claim": 0,
        "missing_or_unusable_price_history": 1,
        "conflicting_decision": 0,
    }
    assert sum(v for k, v in group["claim_counts"].items() if k != "examined") == 10


@pytest.mark.asyncio
async def test_malformed_and_nonfinite_prices_are_excluded_without_crashing():
    async def fetch(symbol):
        if symbol == "A":
            return {"dates": ["2026-01-01", "2026-01-02"], "close": [100, None]}
        if symbol == "B":
            return {"dates": ["2026-01-01", "2026-01-02"], "close": [100, float("nan")]}
        return {"dates": ["2026-01-02", "2026-01-01"], "close": [100, 101]}

    result = {"report": {"sections": {"recommendations": {"by_symbol": {
        s: {"action": "buy", "confidence": 0.8} for s in "ABC"
    }}}}}
    payload = await evaluate_calibration_groups(
        records=[_record("react-1", result, "2026-01-01")],
        fetch_history=fetch, horizon_bars=1,
    )
    counts = payload["groups"][0]["claim_counts"]
    assert counts["missing_or_unusable_price_history"] == 3
    assert counts["evaluated"] == counts["pending_maturity"] == 0


@pytest.mark.asyncio
async def test_mixed_conflict_is_counted_even_when_another_symbol_is_evaluated():
    dates = [day.strftime("%Y-%m-%d") for day in pd.bdate_range("2026-01-01", periods=3)]

    async def fetch(_):
        return {"dates": dates, "close": [100, 101, 102]}

    shown = {"A": {"action": "buy", "confidence": 0.8},
             "B": {"action": "hold", "confidence": 0.5}}
    result = {
        "report": {"sections": {"recommendations": {"by_symbol": shown}}},
        "decision": {"decisions": {
            "A": {"action": "buy", "confidence": 0.8},
            "B": {"action": "buy", "confidence": 0.5},
        }},
    }
    payload = await evaluate_calibration_groups(
        records=[_record("old", result, dates[0])], fetch_history=fetch, horizon_bars=1
    )
    group = payload["groups"][0]
    assert group["runs_evaluated"] == 1
    assert group["runs_skipped"] == 0
    assert group["claim_counts"]["examined"] == 2
    assert group["claim_counts"]["evaluated"] == 1
    assert group["claim_counts"]["conflicting_decision"] == 1


@pytest.mark.asyncio
async def test_grouped_replay_deduplicates_overlapping_claims_not_cross_sections():
    dates = [day.strftime("%Y-%m-%d") for day in pd.bdate_range("2026-01-01", periods=25)]

    async def fetch(_):
        return {"dates": dates, "close": [100 + i for i in range(25)]}

    def snapshot(version, claims):
        return {"decision_snapshot": {
            "source": "react", "formula_version": version,
            "decisions": {s: {"action": a, "confidence": c}
                          for s, (a, c) in claims.items()},
        }}

    records = [
        _record("react-1", snapshot("v1", {"A": ("buy", 0.8), "B": ("buy", 0.8)}), dates[0]),
        _record("react-2", snapshot("v1", {"A": ("buy", 0.8), "C": ("buy", 0.8)}), dates[0]),
        _record("react-3", snapshot("v1", {"A": ("add", 0.8)}), dates[0]),
        _record("react-4", snapshot("v1", {"A": ("buy", 0.7)}), dates[0]),
        _record("react-5", snapshot("v2", {"A": ("buy", 0.8)}), dates[0]),
    ]
    payload = await evaluate_calibration_groups(records=records, fetch_history=fetch)
    groups = {g["formula_version"]: g for g in payload["groups"]}
    v1 = groups["v1"]
    assert v1["predictions"] == 5  # A, B, C, A add, A at a different strength
    assert v1["claim_counts"]["examined"] == 6
    assert v1["claim_counts"]["evaluated"] == 5
    assert v1["claim_counts"]["duplicate_claim"] == 1
    assert sum(v for k, v in v1["claim_counts"].items() if k != "examined") == 6
    assert groups["v2"]["predictions"] == 1
    legacy = await evaluate_confidence_calibration(records=records[:2], fetch_history=fetch)
    assert legacy["predictions"] == 4  # The existing aggregate keeps its legacy record semantics.
