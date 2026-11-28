"""The LLM decision synthesis must survive zero-evidence decisions.

derive_recommendation now returns composite_score=None when no directional
dimension has data (risk is a modifier, never a signal). The synthesis layer
used to format that None with :.0f — TypeError, and the except branch
silently degraded the whole summary to {}. These tests pin the None-safe
rendering and the top_pick tie-break.
"""

from __future__ import annotations

from datetime import date
from unittest.mock import AsyncMock

import pytest

from app.agents.decision_agent import DecisionMakingAgent, _market_context_line
from app.analysis.events import catalyst_context_line
from app.analysis.regime import option_context_line


class _StubLLM:
    """Captures prompts; answers with a fixed synthesis string."""

    def __init__(self) -> None:
        self.prompts: list[str] = []

    async def __call__(self, prompt: str, **kwargs) -> str:
        self.prompts.append(prompt)
        return "Balanced portfolio summary."


def _agent_with_stub() -> tuple[DecisionMakingAgent, _StubLLM]:
    agent = DecisionMakingAgent("test-decision")
    stub = _StubLLM()
    agent.invoke_llm = stub  # type: ignore[method-assign]
    return agent, stub


@pytest.mark.asyncio
async def test_none_score_renders_as_na_and_synthesis_survives() -> None:
    agent, stub = _agent_with_stub()

    result = await agent._llm_decision_synthesis(
        {"AAA": {"action": "hold", "confidence": 0.0, "score": None}}
    )

    assert result["synthesis"] == "Balanced portfolio summary."
    assert "score: n/a" in stub.prompts[0]
    assert result["top_pick"] == "AAA"


@pytest.mark.asyncio
async def test_top_pick_prefers_real_scores_over_none() -> None:
    agent, _ = _agent_with_stub()

    result = await agent._llm_decision_synthesis(
        {
            "AAA": {"action": "hold", "confidence": 0.0, "score": None},
            "BBB": {"action": "add", "confidence": 0.6, "score": 72.5},
        }
    )

    assert result["top_pick"] == "BBB"


@pytest.mark.asyncio
async def test_portfolio_summary_counts_zero_evidence_holds() -> None:
    agent = DecisionMakingAgent("test-decision")

    summary = agent._create_portfolio_summary(
        {
            "AAA": {"action": "hold", "confidence": 0.0},
            "BBB": {"action": "buy", "confidence": 0.8},
        }
    )

    assert summary["total_symbols"] == 2
    assert summary["hold_recommendations"] == 1
    assert summary["buy_recommendations"] == 1
    assert summary["avg_confidence"] == pytest.approx(0.4)


_REGIME = {
    "status": "ok",
    "bars": 300,
    "trend": "bull",
    "volatility_regime": "elevated",
    "drawdown_from_52w_high": -0.0312,
    "price_vs_sma200": 0.0641,
    "vol_ratio_20d_vs_full": 1.4,
}


class TestRegimeAwareSynthesis:
    @pytest.mark.asyncio
    async def test_market_context_line_renders_the_regime(self) -> None:
        line = _market_context_line(_REGIME)

        assert line is not None
        assert "uptrend" in line
        assert "+6.4%" in line
        assert "elevated" in line
        assert "1.4x" in line
        assert "3.1%" in line

    def test_market_context_refuses_unknown_regimes(self) -> None:
        assert _market_context_line(None) is None
        assert _market_context_line({"status": "insufficient_history"}) is None
        # ok block with nothing classifiable to say
        assert _market_context_line({"status": "ok", "bars": 70}) is None

    @pytest.mark.asyncio
    async def test_synthesis_prompt_carries_market_context(self) -> None:
        agent, stub = _agent_with_stub()

        await agent._llm_decision_synthesis(
            {"AAA": {"action": "buy", "confidence": 0.7, "score": 72.0}}, _REGIME
        )

        assert "Market context:" in stub.prompts[0]
        assert "uptrend" in stub.prompts[0]

    @pytest.mark.asyncio
    async def test_synthesis_prompt_without_regime_is_unchanged(self) -> None:
        agent, stub = _agent_with_stub()

        await agent._llm_decision_synthesis(
            {"AAA": {"action": "buy", "confidence": 0.7, "score": 72.0}}
        )

        assert "Market context" not in stub.prompts[0]

    @pytest.mark.asyncio
    async def test_process_extracts_regime_from_risk_state(self) -> None:
        agent, stub = _agent_with_stub()
        agent.llm = stub  # make the synthesis branch fire
        agent._make_decision = AsyncMock(
            return_value={  # type: ignore[method-assign]
                "symbol": "AAA",
                "action": "buy",
                "confidence": 0.7,
                "score": 72.0,
                "component_scores": {},
                "position_size": {},
                "price_targets": {},
                "rationale": "",
                "warnings": [],
            }
        )

        result = await agent.process(
            {
                "symbols": ["AAA"],
                "technical_analysis": {},
                "fundamental_analysis": {},
                "sentiment_analysis": {},
                "risk_assessment": {
                    "risk_by_symbol": {"AAA": {}},
                    "market_regime": _REGIME,
                },
            }
        )

        assert result["llm_summary"]["synthesis"] == "Balanced portfolio summary."
        assert "Market context:" in stub.prompts[0]


_OPTION_COMPLACENT = {
    "status": "ok",
    "regime": "自满",
    "qvix": {"current": 14.85, "as_of": "2026-09-29", "percentile_1y": 0.1389},
    "iv": {},
    "pcr": {},
    "generated_at": "2026-09-30T10:00:00",
}

_OPTION_PANIC = {
    "status": "ok",
    "regime": "恐慌",
    "qvix": {"current": 32.1, "as_of": "2026-09-29", "percentile_1y": 0.802},
    "iv": {},
    "pcr": {},
    "generated_at": "2026-09-30T10:00:00",
}


class TestOptionAwareSynthesis:
    """Iteration 155's option-implied block joins the synthesis context —
    narrative for the LLM only, mirroring _market_context_line's contract."""

    def test_option_context_line_renders_complacency_exactly(self) -> None:
        assert option_context_line(_OPTION_COMPLACENT) == (
            "the options market implies complacency (QVIX 14.85 at the 14% 1-year percentile)"
        )

    def test_option_context_line_renders_panic_and_neutral(self) -> None:
        assert "panic" in option_context_line(_OPTION_PANIC)
        neutral = {**_OPTION_PANIC, "regime": "中性"}
        assert "a neutral state" in option_context_line(neutral)

    def test_option_context_refuses_unknown_blocks(self) -> None:
        assert option_context_line(None) is None
        assert option_context_line({"status": "insufficient_data"}) is None
        # ok block whose qvix carries no current reading
        assert option_context_line({"status": "ok", "regime": "自满", "qvix": {}}) is None

    @pytest.mark.asyncio
    async def test_synthesis_prompt_carries_option_context(self) -> None:
        agent, stub = _agent_with_stub()

        await agent._llm_decision_synthesis(
            {"AAA": {"action": "buy", "confidence": 0.7, "score": 72.0}},
            option_implied=_OPTION_COMPLACENT,
        )

        assert "options market implies complacency" in stub.prompts[0]
        assert "QVIX 14.85" in stub.prompts[0]

    @pytest.mark.asyncio
    async def test_synthesis_prompt_without_option_is_byte_identical(self) -> None:
        decisions = {"AAA": {"action": "buy", "confidence": 0.7, "score": 72.0}}
        agent_plain, stub_plain = _agent_with_stub()
        await agent_plain._llm_decision_synthesis(decisions, _REGIME)

        agent_none, stub_none = _agent_with_stub()
        await agent_none._llm_decision_synthesis(decisions, _REGIME, option_implied=None)

        assert stub_none.prompts[0] == stub_plain.prompts[0]
        assert "options market" not in stub_none.prompts[0]

    @pytest.mark.asyncio
    async def test_synthesis_prompt_joins_both_context_lines_cleanly(self) -> None:
        agent, stub = _agent_with_stub()

        await agent._llm_decision_synthesis(
            {"AAA": {"action": "buy", "confidence": 0.7, "score": 72.0}},
            _REGIME,
            option_implied=_OPTION_COMPLACENT,
        )

        # _market_context_line ends with its own period; the semicolon join
        # must supersede it instead of rendering ".;" mid-prompt.
        prompt = stub.prompts[0]
        assert "; the options market implies complacency" in prompt
        assert ".;" not in prompt

    @pytest.mark.asyncio
    async def test_process_extracts_option_context_from_risk_state(self) -> None:
        agent, stub = _agent_with_stub()
        agent.llm = stub  # make the synthesis branch fire
        agent._make_decision = AsyncMock(
            return_value={  # type: ignore[method-assign]
                "symbol": "AAA",
                "action": "buy",
                "confidence": 0.7,
                "score": 72.0,
                "component_scores": {},
                "position_size": {},
                "price_targets": {},
                "rationale": "",
                "warnings": [],
            }
        )

        result = await agent.process(
            {
                "symbols": ["AAA"],
                "technical_analysis": {},
                "fundamental_analysis": {},
                "sentiment_analysis": {},
                "risk_assessment": {
                    "risk_by_symbol": {"AAA": {}},
                    "option_implied": _OPTION_COMPLACENT,
                },
            }
        )

        assert result["llm_summary"]["synthesis"] == "Balanced portfolio summary."
        assert "options market implies complacency" in stub.prompts[0]


class TestNullScoreExtractors:
    """Degraded blocks carry ``score: null`` — extractors must read that as
    missing evidence (None), not crash on (None - 50) and not coerce it to
    a real 0.0 sample.

    Found by the post-deploy smoke run (2026-09-25): a Yahoo-429 degraded
    run emitted ``overall_score.score = null`` and the fundamental extractor
    raised TypeError, dropping the symbol's decision to the error fallback
    (hold with zero confidence and an error rationale) instead of the
    formula path. Same ``.get(key, default)`` trap as iteration 62's
    score_news — the default only fires when the key is ABSENT.

    The 2026-09-26 review (P1-4) tightened the contract further: the stored
    value for a missing dimension is None. ic_service's dimension
    attribution treats a stored 0.0 as a measured neutral sample, so the
    old 0.0 coercion fabricated IC evidence for symbols that never had
    that dimension's data.
    """

    @pytest.mark.asyncio
    async def test_null_fundamental_score_reads_as_missing(self) -> None:
        agent = DecisionMakingAgent("test-decision")
        score = agent._extract_fundamental_score(
            {"overall_score": {"score": None, "rating": "insufficient_data"}}
        )
        assert score is None

    @pytest.mark.asyncio
    async def test_null_technical_and_sentiment_scores_read_as_missing(self) -> None:
        agent = DecisionMakingAgent("test-decision")
        assert agent._extract_technical_score({"sentiment": {"score": None}}) is None
        assert agent._extract_sentiment_score({"score": None}) is None

    @pytest.mark.asyncio
    async def test_degraded_run_uses_the_formula_path_not_the_error_fallback(
        self, monkeypatch
    ) -> None:
        # The exact shape of the smoke run: null-score fundamental, empty
        # technical, zero-article sentiment, insufficient risk.
        import app.services.ic_service as ic_service_module

        async def static_provider(**kwargs):
            from app.analysis.ic import STATIC_DIMENSION_WEIGHTS

            return dict(STATIC_DIMENSION_WEIGHTS), {
                "mode": "static",
                "weights": dict(STATIC_DIMENSION_WEIGHTS),
            }

        monkeypatch.setattr(ic_service_module, "get_adaptive_dimension_weights", static_provider)

        agent = DecisionMakingAgent("test-decision")
        agent.llm = None

        result = await agent.process(
            {
                "symbols": ["AAPL"],
                "technical_analysis": {},
                "fundamental_analysis": {
                    "AAPL": {"overall_score": {"score": None, "status": "insufficient_data"}}
                },
                "sentiment_analysis": {
                    "sentiment_by_symbol": {"AAPL": {"score": 0, "article_count": 0}}
                },
                "risk_assessment": {
                    "risk_by_symbol": {"AAPL": {"risk_level": "insufficient_data"}}
                },
            }
        )

        decision = result["decisions"]["AAPL"]
        # Formula path: canonical rationale + None for the missing dimension —
        # NOT the "Decision engine error" fallback rationale.
        assert "Decision engine error" not in decision["rationale"]
        assert decision["component_scores"]["fundamental"] is None
        assert decision["action"] == "hold"


class TestComponentScoresPreserveMissingAsNone:
    """The IC attribution loop consumes ``component_scores`` as measured
    samples (ic_service -> decision_dimension_scores): a missing dimension
    must surface as None, never a coerced 0.0 (2026-09-26 review, P1-4).
    """

    @pytest.mark.asyncio
    async def test_missing_blocks_surface_none_not_zero(self) -> None:
        agent = DecisionMakingAgent("test-decision")
        assert agent._extract_fundamental_score({}) is None
        assert agent._extract_fundamental_score({"overall_score": {"score": None}}) is None
        assert agent._extract_technical_score({}) is None
        assert agent._extract_technical_score({"sentiment": {"score": None}}) is None
        assert agent._extract_sentiment_score({}) is None
        assert agent._extract_sentiment_score({"score": None}) is None

    @pytest.mark.asyncio
    async def test_measured_scores_still_extract(self) -> None:
        agent = DecisionMakingAgent("test-decision")
        assert agent._extract_fundamental_score({"overall_score": {"score": 80}}) == 60.0
        assert agent._extract_technical_score({"sentiment": {"score": -40}}) == -40
        assert agent._extract_sentiment_score({"score": 25}) == 25

    @pytest.mark.asyncio
    async def test_neutral_fifty_is_a_real_zero_not_a_missing_dimension(self) -> None:
        # (50-50)*2 = 0.0 from a MEASURED overall score: a genuine neutral
        # vote, distinct from the None a missing dimension carries.
        agent = DecisionMakingAgent("test-decision")
        assert agent._extract_fundamental_score({"overall_score": {"score": 50}}) == 0.0


class TestCatalystAwareSynthesis:
    """Iteration 241: the catalyst window (statutory disclosure deadline or
    any nearer provider event) joins the synthesis context — narrative for
    the LLM only, mirroring _market_context_line's contract."""

    _FINANCIAL = {
        "AAA": {
            "event_calendar": {
                "upcoming": [
                    {
                        "date": "2027-04-30",
                        "type": "earnings_deadline",
                        "title": "年报/一季报披露截止",
                        "detail": {"periods": ["2026年年报", "2027年一季报"]},
                    }
                ],
                "as_of": "2026-11-28",
            },
            "earnings_surprise": {
                "last_4": [
                    {"date": "2026-10-30", "surprise_pct": 2.86},
                    {"date": "2026-08-14", "surprise_pct": -8.17},
                    {"date": "2026-04-24", "surprise_pct": -1.14},
                ]
            },
        }
    }

    def test_line_renders_nearest_event_and_recent_surprises(self) -> None:
        line = catalyst_context_line(self._FINANCIAL, ["AAA"], today="2026-11-28")
        assert line == (
            "Catalyst context: AAA next catalyst 年报/一季报披露截止 2027-04-30 "
            "(in 153d); recent EPS surprises +2.9%, -8.2%."
        )

    def test_line_without_surprises_omits_the_clause(self) -> None:
        financial = {"AAA": {"event_calendar": self._FINANCIAL["AAA"]["event_calendar"]}}
        line = catalyst_context_line(financial, ["AAA"], today="2026-11-28")
        assert line == (
            "Catalyst context: AAA next catalyst 年报/一季报披露截止 2027-04-30 (in 153d)."
        )

    def test_line_refuses_missing_empty_and_past_only(self) -> None:
        assert catalyst_context_line(None, ["AAA"]) is None
        assert catalyst_context_line({}, ["AAA"]) is None
        assert catalyst_context_line({"AAA": {}}, ["AAA"]) is None
        past_only = {
            "AAA": {
                "event_calendar": {
                    "upcoming": [{"date": "2026-11-01", "type": "dividend", "title": "除息日"}]
                },
                "as_of": "2026-11-28",
            }
        }
        assert catalyst_context_line(past_only, ["AAA"], today="2026-11-28") is None

    def test_line_covers_each_symbol_and_caps_at_five(self) -> None:
        financial = {
            sym: {"event_calendar": self._FINANCIAL["AAA"]["event_calendar"]} for sym in "ABCDEFGHI"
        }
        line = catalyst_context_line(financial, list("ABCDEFGHI"), today="2026-11-28")
        assert line.count("next catalyst") == 5
        assert "A next catalyst" in line and "E next catalyst" in line
        assert "F next catalyst" not in line and "G next catalyst" not in line

    @pytest.mark.asyncio
    async def test_synthesis_prompt_carries_catalyst_context(self) -> None:
        agent, stub = _agent_with_stub()

        await agent._llm_decision_synthesis(
            {"AAA": {"action": "buy", "confidence": 0.7, "score": 72.0}},
            financial_data=self._FINANCIAL,
        )

        assert "Catalyst context:" in stub.prompts[0]
        assert "2027-04-30" in stub.prompts[0]
        # The fixture date is fixed; the agent computes days from the LIVE
        # today (no override seam here), so derive the expectation — a
        # hardcoded "in 153d" flakes on every midnight rollover.
        expected_days = (date(2027, 4, 30) - date.today()).days
        assert f"in {expected_days}d" in stub.prompts[0]

    @pytest.mark.asyncio
    async def test_synthesis_prompt_without_catalysts_is_byte_identical(self) -> None:
        decisions = {"AAA": {"action": "buy", "confidence": 0.7, "score": 72.0}}
        agent_plain, stub_plain = _agent_with_stub()
        await agent_plain._llm_decision_synthesis(decisions, _REGIME)

        agent_none, stub_none = _agent_with_stub()
        await agent_none._llm_decision_synthesis(decisions, _REGIME, financial_data=None)

        assert stub_none.prompts[0] == stub_plain.prompts[0]
        assert "Catalyst context" not in stub_none.prompts[0]


class TestSynthesisNarrativeBounds:
    """Iteration 241 follow-ups: the instruction tells the LLM the catalyst
    context is there to be used, and the truncation cap leaves room for the
    three requested sections to actually land."""

    @pytest.mark.asyncio
    async def test_instruction_names_catalyst_context_when_present(self) -> None:
        agent, stub = _agent_with_stub()
        financial = TestCatalystAwareSynthesis._FINANCIAL

        await agent._llm_decision_synthesis(
            {"AAA": {"action": "buy", "confidence": 0.7, "score": 72.0}},
            financial_data=financial,
        )

        assert "catalyst context" in stub.prompts[0]
        assert "nearest catalyst date" in stub.prompts[0]

    @pytest.mark.asyncio
    async def test_long_responses_survive_to_the_cap(self) -> None:
        agent = DecisionMakingAgent("test-decision")

        async def _long(prompt: str, **kwargs) -> str:
            return "x" * 2000

        agent.invoke_llm = _long  # type: ignore[method-assign]
        out = await agent._llm_decision_synthesis(
            {"AAA": {"action": "buy", "confidence": 0.7, "score": 72.0}}
        )
        assert len(out["synthesis"]) == 1200


class TestPriceTargets:
    """Iteration 243: the buy-shaped target invariant — a take-profit must
    land above the current price. 600519 shipped TP=1445.34 with price at
    1472.36 and r1 at 1474.84: 'just below resistance' fell 1.8% BELOW the
    entry, a guaranteed-loss 'profit' target."""

    def _agent(self) -> DecisionMakingAgent:
        return DecisionMakingAgent("test-decision")

    def test_resistance_pressing_price_falls_back_to_gain_target(self) -> None:
        technical = {
            "current_price": 1472.36,
            "support": {"s1": 1442.66},
            "resistance": {"r1": 1474.84},  # +0.2% above price
        }
        targets = self._agent()._calculate_price_targets(technical, {})
        assert targets["take_profit"] == pytest.approx(1472.36 * 1.1)

    def test_resistance_clearing_a_minimal_gain_keeps_r1_anchor(self) -> None:
        technical = {
            "current_price": 100.0,
            "support": {"s1": 95.0},
            "resistance": {"r1": 112.0},  # r1*0.98 = 109.76, +9.8% above price
        }
        targets = self._agent()._calculate_price_targets(technical, {})
        assert targets["take_profit"] == pytest.approx(112.0 * 0.98)

    def test_no_resistance_targets_ten_percent_gain(self) -> None:
        technical = {"current_price": 100.0, "support": {"s1": 95.0}, "resistance": {}}
        targets = self._agent()._calculate_price_targets(technical, {})
        assert targets["take_profit"] == pytest.approx(110.0)

    def test_boundary_r1_just_clears_two_percent(self) -> None:
        # r1*0.98 == price*1.02 exactly: the resistance anchor clears the
        # minimal gain and stays.
        technical = {
            "current_price": 100.0,
            "support": {"s1": 95.0},
            "resistance": {"r1": 100.0 * 1.02 / 0.98},
        }
        targets = self._agent()._calculate_price_targets(technical, {})
        assert targets["take_profit"] == pytest.approx(102.0)

    def test_support_above_price_degrades_stop_to_atr_convention(self) -> None:
        # s1 printing above the price (gap/stale pivots): the s1*0.98 stop
        # would sit ABOVE the entry. The sizing convention (2xATR below the
        # entry) takes over, and the incoherent entry zone is omitted.
        technical = {
            "current_price": 100.0,
            "support": {"s1": 110.0},
            "resistance": {"r1": 120.0},
            "indicators": {"atr_pct": 2.0},
        }
        targets = self._agent()._calculate_price_targets(technical, {})
        assert targets["stop_loss"] == pytest.approx(96.0)  # 100 * (1 - 2*2%)
        assert "entry_zone" not in targets

    def test_support_above_price_without_atr_omits_stop(self) -> None:
        technical = {
            "current_price": 100.0,
            "support": {"s1": 110.0},
            "resistance": {"r1": 120.0},
        }
        targets = self._agent()._calculate_price_targets(technical, {})
        assert "stop_loss" not in targets
        assert "entry_zone" not in targets

    def test_resistance_below_price_omits_the_zone(self) -> None:
        # Price broke above resistance: the zone's upper bound would print
        # below the current price (the entry the zone must bracket).
        technical = {
            "current_price": 100.0,
            "support": {"s1": 95.0},
            "resistance": {"r1": 98.0},
        }
        targets = self._agent()._calculate_price_targets(technical, {})
        assert "entry_zone" not in targets
        assert targets["take_profit"] == pytest.approx(110.0)  # r1 anchor unusable

    def test_bracketing_levels_keep_the_zone(self) -> None:
        # The zone is the two bracketing levels ONLY — no "ideal" inside it.
        # ideal used to copy the current price verbatim (a derived-sounding
        # name over targets.current's value, riding the wire unrendered);
        # the honest shape names what it derives: the s1–r1 band.
        technical = {
            "current_price": 100.0,
            "support": {"s1": 95.0},
            "resistance": {"r1": 112.0},
        }
        targets = self._agent()._calculate_price_targets(technical, {})
        assert targets["entry_zone"] == {"lower": 95.0, "upper": 112.0}

    def test_risk_stop_takes_priority_over_levels(self) -> None:
        technical = {
            "current_price": 100.0,
            "support": {"s1": 95.0},
            "resistance": {"r1": 112.0},
        }
        risk = {"position_recommendation": {"stop_loss_percentage": 5.0}}
        targets = self._agent()._calculate_price_targets(technical, risk)
        assert targets["stop_loss"] == pytest.approx(95.0)  # 100 * (1 - 5%)

    def test_sell_targets_mirror_the_buy_shape(self) -> None:
        # A sell's profit sits BELOW the price and its invalidation stop
        # ABOVE it — the buy-shaped numbers on a sell used to instruct the
        # holder to "take profit" 10% higher.
        technical = {
            "current_price": 100.0,
            "support": {"s1": 95.0},
            "resistance": {"r1": 112.0},
        }
        targets = self._agent()._calculate_price_targets(technical, {}, action="sell")
        assert targets["take_profit"] == pytest.approx(95.0 * 1.02)  # just above support
        assert targets["stop_loss"] == pytest.approx(112.0 * 1.02)  # just above resistance
        assert targets["take_profit"] < 100.0 < targets["stop_loss"]

    def test_sell_with_support_pressing_price_falls_back(self) -> None:
        # s1 barely below the price: s1*1.02 would print ABOVE the entry —
        # the ten-percent downside convention applies. The r1 stop anchor
        # (mirroring the buy-side s1 stop) needs only to clear the price.
        technical = {
            "current_price": 100.0,
            "support": {"s1": 99.5},
            "resistance": {"r1": 100.4},
        }
        targets = self._agent()._calculate_price_targets(technical, {}, action="sell")
        assert targets["take_profit"] == pytest.approx(90.0)
        assert targets["stop_loss"] == pytest.approx(100.4 * 1.02)

    def test_sell_without_levels_uses_downside_target_and_atr_stop(self) -> None:
        technical = {
            "current_price": 100.0,
            "support": {},
            "resistance": {},
            "indicators": {"atr_pct": 2.0},
        }
        targets = self._agent()._calculate_price_targets(technical, {}, action="sell")
        assert targets["take_profit"] == pytest.approx(90.0)
        assert targets["stop_loss"] == pytest.approx(104.0)  # 100 * (1 + 2*2%)

    def test_hold_and_default_keep_the_buy_shape(self) -> None:
        technical = {
            "current_price": 100.0,
            "support": {"s1": 95.0},
            "resistance": {"r1": 112.0},
        }
        agent = self._agent()
        hold = agent._calculate_price_targets(technical, {}, action="hold")
        default = agent._calculate_price_targets(technical, {})
        assert hold["take_profit"] == pytest.approx(112.0 * 0.98)
        assert default == hold  # hold keeps the holder's long-shaped levels
