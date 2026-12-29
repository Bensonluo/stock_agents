"""Deterministic stock observations shared by API contract tests."""

import asyncio
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

WATCH_TIME = datetime(2026, 10, 1, 9, tzinfo=UTC)


def report_fixture(symbols, query):
    quote = {"current_price": 1472.36, "currency": "CNY", "as_of": "2026-10-30T07:00:00+00:00"}
    decision = {"action": "buy", "confidence": 0.72, "decision_status": "assessed", "score": 75}
    evidence = {}
    for symbol in symbols:
        evidence[symbol] = [
            {
                "metric_id": f"{symbol}.fundamental.{name}.{day}",
                "name": name,
                "value": value,
                "unit": "ratio",
                "as_of": day,
                "source": "synthetic",
                "source_ref": f"fixture/{symbol}/{name}/{period}",
                "period": period,
                "period_type": "quarter",
                "basis": "single-quarter",
                "scope": "consolidated",
                "quality": "verified",
            }
            for name, day, period, value in [
                ("gross_margin_sq", "2026-10-28", "2026Q3", 0.284),
                ("gross_margin_sq", "2026-08-18", "2026Q2", 0.321),
                ("debt_ratio", "2026-10-28", "2026Q3", 0.42),
                ("revenue_growth", "2026-10-28", "2026Q3", 0.08),
            ]
        ]
    report = {
        "title": "合成研究 · 澄湖制造",
        "generated_at": "2026-10-30T08:00:00+00:00",
        "executive_summary": "置信度 72%",
        "metadata": {"query": query, "symbols": symbols},
        "sections": {
            "overview": {"market_summary": dict.fromkeys(symbols, quote)},
            "recommendations": {"by_symbol": dict.fromkeys(symbols, decision)},
            "research_synthesis": {
                "audit_verdict": "pass",
                "by_symbol": dict.fromkeys(
                    symbols,
                    {
                        "strongest_counter": "经营现金流尚未同步改善。",
                        "invalidation": "经营现金流尚未同步改善。",
                    },
                ),
            },
            "evidence_index": evidence,
        },
    }
    return {
        "query": query,
        "symbols": symbols,
        "answer": "合成研究",
        "iterations": 1,
        "tools_used": [],
        "cost": 0,
        "report": report,
        "formula_version": "fixture-v1",
    }


class SyntheticAnalysis:
    async def analyze(self, query, symbols, **kwargs):
        await asyncio.sleep(0.1)
        return report_fixture(symbols, query)


async def scripted(question, rows, prior):
    return {"refs": [row["ref"] for row in rows[:2]], "unsupported": "fabricated 999%"}


async def synthetic_review_history(symbol):
    """Two synthetic closing series over the same 20 simulated sessions."""

    if symbol not in ("600000", "000300"):
        return {"status": "unavailable", "reason": "quotes_not_connected"}
    start = date(2026, 10, 8)
    days = [start + timedelta(days=i) for i in range(32)]
    sessions = [
        {"date": day.isoformat(), "close_at": f"{day}T15:00:00+08:00"}
        for day in days
        if day.weekday() < 5
    ][:21]
    change = Decimal("8") if symbol == "600000" else Decimal("12")
    return {
        "adjustment": "consistent",
        "calendar_complete": True,
        "source": "synthetic_prices",
        "calendar_start_at": WATCH_TIME.isoformat(),
        "currency": "CNY",
        "return_basis": "price",
        "sessions": sessions,
        "prices": {row["date"]: float(100 + i * change / 20) for i, row in enumerate(sessions)},
    }
