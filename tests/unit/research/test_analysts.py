"""Tests for the evidence-constrained analyst panel (V2 plan §6)."""

from __future__ import annotations

import asyncio
import json
from datetime import date

from app.research import attach_analyst_panel, synthesize


def _technical(*, trend: str = "bullish", score: int = 40) -> dict:
    return {
        "status": "available",
        "signals": {"trend": trend},
        "sentiment": {"score": score},
        "weekly_sma": {"alignment": {"state": "bullish", "weeks_in_state": 12}},
    }


def _synthesis() -> dict:
    return synthesize(
        {
            "symbols": ["AAPL"],
            "market_data": {"AAPL": {"as_of": date.today().isoformat()}},
            "technical_analysis": {"AAPL": _technical()},
            "fundamental_analysis": {
                "AAPL": {
                    "overall_score": {"score": 70},
                    "quality": {"status": "available", "red_flags": []},
                }
            },
            "risk_assessment": {"AAPL": {"risk_level": "medium", "metrics": {}}},
        }
    )


def _llm_responding(payload: dict) -> object:
    class FakeLLM:
        async def ainvoke(self, messages):
            from langchain_core.messages import AIMessage

            return AIMessage(content=json.dumps({"symbols": payload}, ensure_ascii=False))

    return FakeLLM()


class TestAnalystPanel:
    def test_missing_llm_degrades(self) -> None:
        result = asyncio.run(attach_analyst_panel(_synthesis(), llm=None))

        assert all("analysts" not in e and "pm" not in e for e in result["per_symbol"].values())

    def test_valid_panel_attaches_roles_and_pm(self) -> None:
        panel = {
            "AAPL": {
                "technical": {
                    "view": "Trend intact.",
                    "cites": ["technical_analysis.signals+weekly_sma"],
                },
                "fundamental": {
                    "view": "Quality fine.",
                    "cites": ["technical_analysis.signals+weekly_sma"],
                },
                "valuation": {
                    "view": "Range wide.",
                    "cites": ["technical_analysis.signals+weekly_sma"],
                },
                "event": {"view": "None due.", "cites": ["technical_analysis.signals+weekly_sma"]},
                "pm": {
                    "thesis": "Hold with discipline.",
                    "horizon": "medium",
                    "conditions": ["Respect 5% cap"],
                    "invalidation": "Weekly alignment flips",
                    "committee_verdict": "approve",
                },
            }
        }

        result = asyncio.run(attach_analyst_panel(_synthesis(), llm=_llm_responding(panel)))

        entry = result["per_symbol"]["AAPL"]
        assert set(entry["analysts"]) == {"technical", "fundamental", "valuation", "event"}
        assert entry["pm"]["committee_verdict"] == "approve"
        assert entry["pm"]["thesis"] == "Hold with discipline."

    def test_unknown_citation_gets_role_dropped(self) -> None:
        panel = {
            "AAPL": {
                "technical": {"view": "Made-up source.", "cites": ["fabricated_ref"]},
                "fundamental": {
                    "view": "Fine.",
                    "cites": ["technical_analysis.signals+weekly_sma"],
                },
            }
        }

        result = asyncio.run(attach_analyst_panel(_synthesis(), llm=_llm_responding(panel)))

        analysts = result["per_symbol"]["AAPL"]["analysts"]
        assert "technical" not in analysts
        assert "fundamental" in analysts

    def test_empty_citations_dropped(self) -> None:
        panel = {"AAPL": {"technical": {"view": "No cites.", "cites": []}}}

        result = asyncio.run(attach_analyst_panel(_synthesis(), llm=_llm_responding(panel)))

        assert all("analysts" not in e for e in result["per_symbol"].values())

    def test_pm_not_restating_verdict_is_dropped(self) -> None:
        panel = {
            "AAPL": {
                "pm": {
                    "thesis": "Buy everything.",
                    "committee_verdict": "strong_buy",  # actual verdict is "approve"
                }
            }
        }

        result = asyncio.run(attach_analyst_panel(_synthesis(), llm=_llm_responding(panel)))

        entry = result["per_symbol"]["AAPL"]
        assert "pm" not in entry

    def test_garbage_output_degrades(self) -> None:
        class GarbageLLM:
            async def ainvoke(self, messages):
                from langchain_core.messages import AIMessage

                return AIMessage(content="no json here")

        result = asyncio.run(attach_analyst_panel(_synthesis(), llm=GarbageLLM()))

        assert all("analysts" not in e for e in result["per_symbol"].values())

    def test_llm_exception_degrades(self) -> None:
        class ExplodingLLM:
            async def ainvoke(self, messages):
                raise RuntimeError("down")

        result = asyncio.run(attach_analyst_panel(_synthesis(), llm=ExplodingLLM()))

        assert all("analysts" not in e for e in result["per_symbol"].values())

    def test_empty_debate_does_not_kill_panel(self) -> None:
        """debate.get("bull_points") without a default raised ``None + []``
        TypeError inside _request_panel, degrading the panel for every symbol
        at once. An entry whose debate carries no point lists must still
        build its payload and attach a valid panel."""
        synthesis = _synthesis()
        synthesis["per_symbol"]["AAPL"]["debate"] = {}  # no bull/bear point lists

        panel = {
            "AAPL": {
                "technical": {
                    "view": "Thin debate, no evidence refs.",
                    "cites": ["deterministic_synthesis"],
                }
            }
        }

        result = asyncio.run(attach_analyst_panel(synthesis, llm=_llm_responding(panel)))

        assert "technical" in result["per_symbol"]["AAPL"]["analysts"]


class TestDegradationSpeaks:
    """Every path that attaches nothing must leave a log trace.

    Live evidence (2026-11-28, 600519): the synthesis node finished in 17s
    with the narrative attached but NO analysts/pm keys and ZERO panel log
    lines — the silent ``_validate_panel`` → ``{}`` paths (unparsable LLM
    output, wrong shape, all views citation-dropped) left the drop
    undiagnosable. Same lesson as the empty-message TimeoutError: silent
    degradation is forbidden; every no-op path speaks.
    """

    def test_unparsable_payload_warns(self, monkeypatch) -> None:
        warnings: list[str] = []
        monkeypatch.setattr(
            "app.research.analysts.logger.warning", lambda msg: warnings.append(str(msg))
        )

        class GarbageLLM:
            async def ainvoke(self, messages):
                from langchain_core.messages import AIMessage

                return AIMessage(content="not json")

        asyncio.run(attach_analyst_panel(_synthesis(), llm=GarbageLLM()))

        assert warnings, "unparsable payload must log a warning"
        assert any("panel" in w.lower() for w in warnings)

    def test_wrong_top_level_shape_warns(self, monkeypatch) -> None:
        warnings: list[str] = []
        monkeypatch.setattr(
            "app.research.analysts.logger.warning", lambda msg: warnings.append(str(msg))
        )

        class WrongShapeLLM:
            async def ainvoke(self, messages):
                from langchain_core.messages import AIMessage

                return AIMessage(content='{"results": {"AAPL": {}}}')

        asyncio.run(attach_analyst_panel(_synthesis(), llm=WrongShapeLLM()))

        assert warnings, "wrong payload shape must log a warning"

    def test_all_views_dropped_warns(self, monkeypatch) -> None:
        """Well-formed payload whose every view fails citation checks — the
        panel attaches nothing and must say so."""
        warnings: list[str] = []
        monkeypatch.setattr(
            "app.research.analysts.logger.warning", lambda msg: warnings.append(str(msg))
        )

        panel = {"AAPL": {"technical": {"view": "No usable cites.", "cites": []}}}

        asyncio.run(attach_analyst_panel(_synthesis(), llm=_llm_responding(panel)))

        assert warnings, "zero attached symbols must log a warning"

    def test_valid_panel_stays_quiet(self, monkeypatch) -> None:
        warnings: list[str] = []
        monkeypatch.setattr(
            "app.research.analysts.logger.warning", lambda msg: warnings.append(str(msg))
        )

        panel = {
            "AAPL": {
                "technical": {
                    "view": "Trend intact.",
                    "cites": ["technical_analysis.signals+weekly_sma"],
                },
                "pm": {
                    "thesis": "Hold per committee.",
                    "horizon": "mid",
                    "conditions": [],
                    "invalidation": "trend break",
                    "committee_verdict": "approve",
                },
            }
        }

        result = asyncio.run(attach_analyst_panel(_synthesis(), llm=_llm_responding(panel)))

        assert result["per_symbol"]["AAPL"]["analysts"]["technical"]["view"] == "Trend intact."
        assert not warnings, "a fully-attached panel must not warn"
