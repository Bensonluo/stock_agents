"""Serve an isolated, offline synthetic research workspace."""

import argparse
import asyncio
import json
import os
import sys
import tempfile
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

NOW = datetime.now(UTC)
WATCH_TIME = datetime(2026, 10, 1, 9, tzinfo=UTC)
CHECK_TIME = datetime(2026, 10, 20, 9, tzinfo=UTC)
REVIEW_TIME = datetime(2026, 10, 21, 9, tzinfo=UTC)
BIND_TIME = datetime(2026, 12, 1, 9, tzinfo=UTC)
CYCLE_TIME = datetime(2026, 12, 2, 16, tzinfo=UTC)


def seed_plan(db):
    """Run a fixed strategy, archive its input and bind its saved plan."""
    from app.api.routes import quant
    from app.quant.binding.binding import bind, reconcile_event
    from app.quant.binding.preview import create_preview
    from app.quant.execution.daily_cycle import run_paper_daily_cycle
    from app.quant.execution.ledger import QuantLedger
    from app.quant.plans.service import create_plan
    from app.storage import database
    from tests.unit.quant.conftest import synthetic_panel

    panel = synthetic_panel(end="2026-12-01", market="cn")
    request = quant.QuantBacktestRequest(
        symbols=list(panel.symbols), strategies=["defensive"], rebalance_freq="daily",
        export_inputs=True,
    )

    async def backtest_loader(**_kwargs):
        return panel, {"market": panel.market, "bars": panel.n_bars}

    class SeedDateTime(datetime):
        @classmethod
        def now(cls, tz=None):
            return BIND_TIME.astimezone(tz) if tz else BIND_TIME.replace(tzinfo=None)

    original_clock = quant.datetime
    quant.datetime = SeedDateTime
    try:
        experiment_id = asyncio.run(quant.quant_backtest_endpoint(request, loader=backtest_loader))[
            "experiment_id"
        ]
    finally:
        quant.datetime = original_clock

    ledger = QuantLedger(database.DB_PATH)
    quant._LEDGER_SINGLETON = ledger
    with db._get_connection() as conn:
        plan = create_plan(conn, "local", "合成策略计划", experiment_id, None, "plan", BIND_TIME)
        preview = create_preview(conn, "local", {
            "plan_id": plan["id"], "plan_version": 1, "idempotency_key": "preview",
            "account_template": {"name": "合成模拟账户", "market": "cn", "initial_cash": 100000},
        }, BIND_TIME)
        conn.commit()
        confirmation = {
            "plan_version": 1,
            "recompute_experiment_id": preview["recompute"]["account_conditions"]["experiment_id"],
            "first_effective_day_unknown": "由下一次例行调仓决定",
        }
        binding = bind(conn, ledger, "local", {
            "preview_id": preview["preview_id"], "idempotency_key": "binding",
            "confirmed": confirmation,
        }, BIND_TIME)
        reconcile_event(conn, "local", binding, BIND_TIME)
        conn.commit()

    cycle_panel = synthetic_panel(end="2026-12-02", market="cn")

    async def loader(**_kwargs):
        return cycle_panel, {"market": "cn", "bars": cycle_panel.n_bars}

    cycle = asyncio.run(run_paper_daily_cycle(
        ledger=ledger, loader=loader, marks_fetcher=None, actions_fetcher=None,
        account_id=binding["account"]["account_id"], now=CYCLE_TIME,
    ))
    return {"experiment_id": experiment_id, "plan_id": plan["id"],
            "preview_id": preview["preview_id"], "binding_id": binding["binding"]["id"],
            "account_id": binding["account"]["account_id"], "cycle": cycle}


def seed_automations(thesis_id):
    """Run the two offline research workflows and prepare a bounded experiment."""
    from app.api.routes import automation
    from app.config import settings
    from app.services.automation.materials import (
        FixedSampleAnnouncementProvider,
        FixedSampleMaterialsProvider,
    )
    from app.services.automation.model_port import ScriptedModel
    from app.services.automation.strategy_experiment import make_plan, propose_mapping

    fixtures = ROOT / "tests/unit/services/automation/fixtures"
    cases = json.loads((fixtures / "announcement_cases.json").read_text())
    materials = json.loads((fixtures / "counter_materials.json").read_text())
    case = cases[0]
    document = {
        "symbol": "600000", "period": "2024", "issuer": "合成公司",
        "disclosed_at": "2025-04-01T00:00:00+00:00", "version": "v1",
        "version_confirmed": True,
        "cells": [{"field": "revenue", "period": "2024", "page": 4, "row": "revenue",
                   "column": "2024", "value": str(100 + case["case"]), "currency": "CNY",
                   "unit": "yuan", "scope": "consolidated"}],
    }
    original = (automation.announcement_provider, automation.materials_provider,
                automation.LLMModel, automation.get_llm, automation.now,
                settings.research_automation_announcement_enabled,
                settings.research_automation_counter_enabled)
    try:
        automation.announcement_provider = FixedSampleAnnouncementProvider([document])
        automation.materials_provider = FixedSampleMaterialsProvider(materials)
        automation.LLMModel = lambda _client: ScriptedModel(['["profit grows"]'])
        automation.get_llm = lambda: None
        automation.now = lambda: REVIEW_TIME
        settings.research_automation_announcement_enabled = True
        settings.research_automation_counter_enabled = True
        announcement = automation.create_run(automation.RunInput(
            kind="announcement_check", subject={"symbol": "600000", "period": "2024",
                                                  "field": "revenue"},
            expected_version=0, idempotency_key="automation-a",
        ))
        counter = automation.create_run(automation.RunInput(
            kind="counter_research", subject={"thesis_id": thesis_id},
            expected_version=0, idempotency_key="automation-b",
        ))
    finally:
        (automation.announcement_provider, automation.materials_provider,
         automation.LLMModel, automation.get_llm, automation.now,
         settings.research_automation_announcement_enabled,
         settings.research_automation_counter_enabled) = original
    proposal = propose_mapping("quality and momentum", ScriptedModel([
        '{"strategy":"cross_sectional","param_sets":[{"selection_buffer":0.2}]}'
    ]))
    experiment_plan = make_plan("quality and momentum", proposal,
                                ["2025-11-01", "2026-12-01"], 280)
    return {"announcement_run_id": announcement["id"], "counter_run_id": counter["id"],
            "strategy_experiment_plan": experiment_plan}


def seed():
    """Populate the configured database through the application's service interfaces."""
    import pandas as pd

    from app.api.routes import research, research_scheduler  # noqa: F401
    from app.research.debate import bull_bear_debate
    from app.services.portfolio import service as portfolio
    from app.services.portfolio.prices import FixedSamplePriceProvider, Instrument, PriceSnapshot
    from app.services.report_service import ReportService
    from app.services.research import checks, inbox, providers, records, risk_limits, risk_tags
    from app.services.research.scheduler import run_round
    from app.storage import database, portfolio_store
    from app.tools.data.cn_quarterly import CumulativeStatement, FixedSampleProvider, ProviderResult
    from scripts.acceptance.serve_report_samples import build_samples

    db = database.get_database()
    reports = {}
    for sample in build_samples():
        if sample.state != "neutral_hold":
            continue
        thread_id = f"{'react' if sample.mode == 'react' else 'workflow'}-acceptance"
        payload = json.loads(json.dumps(sample.payload, ensure_ascii=False).replace("TEST", "600000"))
        if sample.mode == "react":
            packet = {
                "technical_analysis": {"signals": {"trend": "bullish"}, "sentiment": {"score": 35}},
                "fundamental_analysis": {"quality": {"revenue_trend": {"cagr": -0.05}}},
            }
            synthesis = {"per_symbol": {"600000": {
                "debate": bull_bear_debate("600000", packet), "committee": {"verdict": "observe"},
            }}}
            section = ReportService.build_sections({
                "symbols": ["600000"], "query": "合成研究样例", "research_synthesis": synthesis,
            })["research_synthesis"]
            payload["report"]["sections"]["research_synthesis"] = section
        payload["decision_snapshot"] = {
            "source": sample.mode,
            "formula_version": "synthetic",
            "observed_at": WATCH_TIME.isoformat(),
            "decisions": {"600000": {"action": "hold", "confidence": 0.6}},
        }
        db.create_record(database.AnalysisRecord(
            thread_id=thread_id, symbols='["600000"]', query="合成研究样例",
            status="completed", result=json.dumps(payload, ensure_ascii=False),
            created_at=WATCH_TIME.isoformat(), updated_at=WATCH_TIME.isoformat(),
        ))
        db.update_record(thread_id, created_at=WATCH_TIME.isoformat())
        reports[sample.mode] = thread_id

    rule = {"kind": "metric", "metric": "gross_margin_sq", "operator": ">=",
            "threshold": "0.30", "target_period": "2026Q3"}
    watch = records.create_watch({
        "market": "CN", "symbol": "600000", "source_thread_id": reports["react"],
        "statement": "单季毛利率达到 30%", "direction": "up", "horizon_bars": 20,
        "benchmark": "000300", "rule": rule, "idempotency_key": "watch-primary",
    }, WATCH_TIME)
    missing = records.create_watch({
        "market": "CN", "symbol": "600001", "statement": "等待补充数据",
        "rule": {**rule, "metric": "missing_sample"}, "idempotency_key": "watch-missing",
    }, WATCH_TIME)
    other = []
    for status, symbol in (("paused", "600002"), ("archived", "600003")):
        item = records.create_watch({"market": "CN", "symbol": symbol, "statement": status,
                                     "rule": rule, "idempotency_key": f"watch-{status}"},
                                    WATCH_TIME)
        other.append((status, item))
    statements = [
        CumulativeStatement(symbol, date(2026, quarter * 3, (31, 30, 30)[quarter - 1]),
                            2026, quarter, Decimal(revenue), Decimal(cost), "元", "CNY",
                            "合并", "initial", f"2026-10-{10 + quarter:02d}T18:00:00+00:00",
                            "fixed_sample")
        for symbol in ("600000", "600002", "600003")
        for quarter, revenue, cost in ((1, "100", "68.2"), (2, "200", "136.1"),
                                       (3, "300", "207.7"))
    ]
    providers.register_evidence_provider("gross_margin_sq", providers.QuarterlyEvidenceProvider(
        FixedSampleProvider(ProviderResult(statements, "ok"))
    ))
    asyncio.run(run_round(now=CHECK_TIME, check_runner=checks.run_check, round_id="acceptance"))
    old_clock = research.now
    research.now = lambda: REVIEW_TIME
    try:
        for (status, item), action in zip(other, ("snooze", "maintain"), strict=True):
            check = records.detail(item["watch_item"]["id"])["checks"][-1]
            body = {"item_version": 1, "action": action}
            if action == "snooze":
                body["snooze_until"] = datetime(2026, 12, 25, tzinfo=UTC)
            else:
                body["reason"] = "合成复查：暂时维持原判断"
            research.resolve(check["id"], research.ReviewInput(**body))
            records.set_status(item["watch_item"]["id"], status, REVIEW_TIME)
    finally:
        research.now = old_clock

    instruments = {s: Instrument("us", "USD", "technology" if s != "C" else "other")
                   for s in "ABCD"}
    prices = pd.DataFrame({s: range(100, 165) for s in instruments},
                          index=pd.date_range("2025-09-01", periods=65))
    portfolio.provider = FixedSamplePriceProvider(instruments, PriceSnapshot(prices))
    book = portfolio_store.create({"name": "合成观察组合", "market": "us", "currency": "USD",
                                   "idempotency_key": "book"}, NOW)
    book = portfolio.update_positions(book["id"], {
        "positions": [{"symbol": s, "weight": w} for s, w in
                      (("A", "0.2"), ("B", "0.2"), ("C", "0.3"))],
        "expected_version": 1, "idempotency_key": "positions",
    }, NOW)
    scenario = portfolio.scenario(book["id"], {
        "add": {"symbol": "D", "weight": "0.1", "funding": "cash"},
        "stress": [{"sector": "technology", "shock": "-0.1"}], "window_days": 120,
        "expected_version": 2, "idempotency_key": "scenario",
    }, NOW)
    risk_tags.put_tag(watch["thesis"]["id"], {
        "tag": "margin", "label": "毛利率", "confirmed": True,
    }, now=NOW)
    limit = risk_limits.create_limit({"portfolio_id": book["id"], "metric": "max_single_weight",
                                     "threshold": "0.2"}, now=NOW)
    risk_limits.evaluate_limits(book["id"], now=NOW)
    detail = records.detail(watch["watch_item"]["id"])
    checks_list = detail["checks"]
    plan = seed_plan(db)
    automations = seed_automations(watch["thesis"]["id"])
    return {
        **plan, **automations,
        "reports": reports, "watch_item_id": watch["watch_item"]["id"],
        "missing_watch_item_id": missing["watch_item"]["id"],
        "check_id": checks_list[-1]["id"] if checks_list else None,
        "check_outcome": checks_list[-1]["outcome"] if checks_list else None,
        "inbox": inbox.list_inbox(NOW, status="all")["items"],
        "portfolio_id": book["id"], "scenario_id": scenario["scenario_id"],
        "risk_limit_id": limit["id"],
        "urls": {
            "watch": f"/stock/watchlist/{watch['watch_item']['id']}",
            "review": f"/stock/reviews/{checks_list[-1]['id']}",
            "plan": f"/stock/plans/{plan['plan_id']}",
            "paper": f"/stock/paper?account_id={plan['account_id']}",
            "react": f"/stock/result?thread_id={reports['react']}&mode=react",
            "pipeline": f"/stock/result?thread_id={reports['pipeline']}&mode=pipeline",
        },
        "timeline": {"watch": WATCH_TIME.isoformat(), "disclosures": [
            "2026-10-11T18:00:00+00:00", "2026-10-12T18:00:00+00:00",
            "2026-10-13T18:00:00+00:00"], "check": CHECK_TIME.isoformat(),
            "reviews": REVIEW_TIME.isoformat(), "binding": BIND_TIME.isoformat(),
            "cycle": CYCLE_TIME.isoformat(), "now": NOW.isoformat()},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8879)
    parser.add_argument("--seed-only", action="store_true")
    args = parser.parse_args()
    os.environ.update(
        CHECKPOINT_BACKEND="memory", AKSHARE_ENABLED="false", YFINANCE_ENABLED="false",
        FINNHUB_ENABLED="false", DAILY_RUN_ENABLED="false", QUANT_PAPER_DAILY_ENABLED="false",
        RESEARCH_WORKSPACE_MODE="single",
    )
    import app.storage.database as storage

    with tempfile.TemporaryDirectory(prefix="stock-research-samples-") as directory:
        storage.DB_PATH = Path(directory) / "samples.db"
        storage.Database._instance = None
        storage._db_instance = None
        manifest = seed()
        print(json.dumps(manifest, ensure_ascii=False, indent=2), flush=True)
        if not args.seed_only:
            import uvicorn

            from app.api.routes.quant_automation import get_benchmark_fetcher
            from app.main import app

            async def no_benchmark(_symbol):
                return None

            app.dependency_overrides[get_benchmark_fetcher] = lambda: no_benchmark
            uvicorn.run(app, host="127.0.0.1", port=args.port)


if __name__ == "__main__":
    main()
