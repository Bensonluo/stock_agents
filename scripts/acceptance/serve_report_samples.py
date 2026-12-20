"""Serve synthetic report records from an isolated temporary history database."""

import argparse
import json
import os
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


@dataclass(frozen=True)
class Sample:
    thread_id: str
    mode: str
    state: str
    provenance: str
    payload: dict[str, Any]


def build_samples() -> list[Sample]:
    """Construct synthetic archived response payloads without fetching market data."""
    from app.react_agent.react_agent import _build_report_data
    from app.services.report_service import ReportService, derive_recommendation

    states = ("no_quotes", "all_empty", "neutral_hold", "risk_limited", "real_zero",
              "missing_strength", "mixed")
    samples = []
    for mode in ("pipeline", "react"):
        for state in states:
            symbols = ["TEST", "OTHER"] if state == "mixed" else ["TEST"]
            technical = {"signals": {"trend": "neutral"}, "sentiment": {"score": 0}}
            fundamental = {"overall_score": 50, "recommendation": "hold"}
            if state == "risk_limited":
                technical = {"signals": {"trend": "bullish"}, "sentiment": {"score": 80}}
                fundamental = {"overall_score": 90, "recommendation": "buy"}
            if state == "no_quotes":
                technical = {"status": "insufficient_data"}
            if state == "all_empty":
                technical, fundamental = {}, {}
            if state == "real_zero":
                technical = {"signals": {"trend": "bearish"}, "sentiment": {"score": -100}}
                fundamental = {"overall_score": 0, "recommendation": "sell"}

            if mode == "pipeline" and state != "risk_limited":
                def pipeline_decision(symbol: str, tech: dict, fund: dict) -> dict:
                    rec = derive_recommendation(symbol, fund, tech, {}, {})
                    return {
                        "symbol": symbol,
                        "action": rec["action"],
                        "decision_status": (
                            "insufficient_data" if rec["composite_score"] is None else "assessed"
                        ),
                        "confidence": rec["confidence"],
                        "score": rec["composite_score"],
                        "rationale": rec["reasoning"],
                    }

                decisions = {"TEST": pipeline_decision("TEST", technical, fundamental)}
                if state == "mixed":
                    decisions["OTHER"] = pipeline_decision("OTHER", {}, {})
                data = {
                    "symbols": symbols, "query": "研究样例",
                    "technical_analysis": {"TEST": technical},
                    "fundamental_analysis": {"TEST": fundamental},
                    "decision": {"decisions": decisions},
                }
                provenance = "pipeline_engine"
            else:
                tools = {"analyze_technical": {"TEST": technical},
                         "analyze_fundamental": {"TEST": fundamental}}
                data = _build_report_data(
                    {"symbols": symbols, "query": "研究样例", "tool_results": tools}
                )
                provenance = "react_committee_gate" if state == "risk_limited" else "react_builder"

            if state == "all_empty" and mode == "react":
                # The older report-only ReAct shape has no decision block;
                # the report builder derives its unavailable recommendation.
                data.pop("decision")
                provenance = "react_builder: report-derived without decision block"
            else:
                decision = data["decision"]["decisions"]["TEST"]
                if state == "real_zero":
                    decision["confidence"] = 0.0
                    provenance = "synthetic_override: confidence"
                if state == "missing_strength":
                    decision["confidence"] = None
                    provenance = "synthetic_override: confidence"
                if state == "mixed":
                    data["decision"]["portfolio_summary"] = {"total_symbols": 2}
            report = ReportService.build_report(data)
            report["generated_at"] = "2026-01-01T00:00:00"
            if mode == "pipeline":
                payload = {**data, "report": report}
            else:
                payload = {"answer": "合成研究样例。", "report": report, "iterations": 0,
                           "tools_used": [], "cost": 0, "symbols": symbols, "query": "研究样例"}
            samples.append(Sample(f"{'workflow' if mode == 'pipeline' else 'react'}-sample-{state}",
                                  mode, state, provenance, payload))
    return samples


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    os.environ.update(CHECKPOINT_BACKEND="memory", AKSHARE_ENABLED="false",
                      YFINANCE_ENABLED="false", FINNHUB_ENABLED="false",
                      DAILY_RUN_ENABLED="false", QUANT_PAPER_DAILY_ENABLED="false")
    import uvicorn

    import app.storage.database as storage

    with tempfile.TemporaryDirectory(prefix="stock-report-samples-") as directory:
        storage.DB_PATH = Path(directory) / "history.db"
        storage.Database._instance = None
        storage._db_instance = None
        db = storage.get_database()
        samples = build_samples()
        for sample in samples:
            symbols = sample.payload.get("symbols") or sample.payload["report"]["metadata"]["symbols"]
            db.create_record(storage.AnalysisRecord(
                thread_id=sample.thread_id, symbols=json.dumps(symbols), query="研究样例",
                status="completed", result=json.dumps(sample.payload, ensure_ascii=False),
            ))
        manifest = [{"thread_id": s.thread_id, "mode": s.mode, "state": s.state,
                     "provenance": s.provenance,
                     "result_url": f"/stock/result?thread_id={s.thread_id}&mode={s.mode}"}
                    for s in samples]
        print(json.dumps(manifest, ensure_ascii=False, indent=2), flush=True)
        from app.main import app

        uvicorn.run(app, host="127.0.0.1", port=args.port)


if __name__ == "__main__":
    main()
