"""Decision making agent for investment recommendations."""

from datetime import datetime
from typing import Any

from app.agents.base import StatelessAgent
from app.analysis.events import catalyst_context_line
from app.analysis.ic import DECISION_FORMULA_VERSION
from app.analysis.regime import (
    decision_warnings,
    option_context_line,
    option_regime_warnings,
    regime_warnings,
)
from app.analysis.sizing import RISK_BUDGET_PCT, STOP_MULTIPLE, atr_position_size
from app.orchestration.state import AgentState
from app.services.report_service import derive_recommendation
from app.utils.llm_language import OUTPUT_LANGUAGE_RULE, report_language
from app.utils.logging import get_logger

logger = get_logger(__name__)


class DecisionMakingAgent(StatelessAgent):
    """Agent responsible for making investment decisions.

    This agent:
    - Aggregates signals from all analysis agents
    - Weights different factors (technical, fundamental, sentiment, risk)
    - Generates investment decisions (buy/sell/hold)
    - Calculates position sizing
    - Provides decision rationale
    - Suggests entry/exit points
    """

    async def process(self, state: AgentState) -> dict[str, Any]:
        """Process investment decision making.

        Args:
            state: Current agent state

        Returns:
            Dictionary containing investment decisions
        """
        symbols = state.get("symbols", [])
        technical = state.get("technical_analysis", {})
        fundamental = state.get("fundamental_analysis", {})

        # Get sentiment data - it's structured with sentiment_by_symbol inside
        sentiment_analysis = state.get("sentiment_analysis", {})
        if sentiment_analysis and isinstance(sentiment_analysis, dict):
            sentiment = sentiment_analysis.get("sentiment_by_symbol", sentiment_analysis)
        else:
            sentiment = {}

        # Get risk data - it's structured with risk_by_symbol inside
        risk_assessment = state.get("risk_assessment", {})
        if risk_assessment and isinstance(risk_assessment, dict):
            risk = risk_assessment.get("risk_by_symbol", risk_assessment)
            market_regime = risk_assessment.get("market_regime")
            option_implied = risk_assessment.get("option_implied")
        else:
            risk = {}
            market_regime = None
            option_implied = None

        if not symbols:
            logger.warning("No symbols for decision making")
            return {}

        logger.info(f"Making investment decisions for {len(symbols)} symbols")
        logger.info(
            f"Data available - technical: {bool(technical)}, fundamental: {bool(fundamental)}, sentiment: {bool(sentiment)}, risk: {bool(risk)}"
        )

        results = {}
        # The reasoning is written in the language the report was asked in.
        lang = report_language(state.get("query") or "", symbols)

        # IC-driven dimension weights: the measured predictive power of each
        # dimension feeds back into the composite blend (static 45/30/15
        # until every dimension clears the evidence gates). The provider
        # never raises; failures degrade to the static blend with the
        # reason recorded in the provenance it returns.
        from app.services.ic_service import get_adaptive_dimension_weights

        dimension_weights, weights_provenance = await get_adaptive_dimension_weights()

        for symbol in symbols:
            try:
                decision = await self._make_decision(
                    symbol,
                    technical.get(symbol, {}) if isinstance(technical, dict) else technical,
                    fundamental.get(symbol, {}) if isinstance(fundamental, dict) else fundamental,
                    sentiment.get(symbol, {}) if isinstance(sentiment, dict) else sentiment,
                    risk.get(symbol, {}) if isinstance(risk, dict) else risk,
                    market_regime=market_regime,
                    option_implied=option_implied,
                    dimension_weights=dimension_weights,
                    lang=lang,
                )
                if decision:
                    results[symbol] = decision
            except Exception as e:
                logger.error(f"Error making decision for {symbol}: {e}")
                # Conservative fallback: a dropped symbol means NO
                # recommendation at all — hold with zero confidence keeps
                # the report schema and symbol coverage intact.
                results[symbol] = {
                    "symbol": symbol,
                    "action": "hold",
                    "decision_status": "insufficient_data",
                    "confidence": 0.0,
                    "score": None,
                    "component_scores": {},
                    "position_size": None,
                    "price_targets": {},
                    "rationale": f"Decision engine error ({type(e).__name__}); defaulted to hold",
                    "warnings": [],
                }

        # Use LLM for final decision synthesis if available
        llm_summary = None
        if self.llm and results:
            financial_data = state.get("financial_data") or None
            llm_summary = await self._llm_decision_synthesis(
                results, market_regime, option_implied, financial_data=financial_data
            )

        return {
            "decisions": results,
            "llm_summary": llm_summary,
            "portfolio_summary": self._create_portfolio_summary(results),
            "dimension_weights": weights_provenance,
            # Vintage stamp: the IC replay that feeds adaptive weights only
            # counts same-version runs — bumping this constant starts a new
            # evidence epoch instead of tuning the new formula on the old
            # one's targets.
            "formula_version": DECISION_FORMULA_VERSION,
            "timestamp": datetime.now().isoformat(),
        }

    async def _make_decision(
        self,
        symbol: str,
        technical: dict,
        fundamental: dict,
        sentiment: dict,
        risk: dict,
        *,
        market_regime: dict | None = None,
        option_implied: dict | None = None,
        dimension_weights: dict[str, float] | None = None,
        lang: str = "zh",
    ) -> dict[str, Any]:
        """Make investment decision for a single symbol.

        Args:
            symbol: Stock symbol
            technical: Technical analysis results
            fundamental: Fundamental analysis results
            sentiment: Sentiment analysis results
            risk: Risk assessment results

        Returns:
            Decision dictionary
        """
        # Component scores feed the dimension-IC attribution loop (ic_service
        # -> decision_dimension_scores), not just display: a missing
        # dimension must stay None — a coerced 0.0 would be replayed as a
        # measured neutral sample and fabricate IC evidence.
        scores = {
            "technical": self._extract_technical_score(technical),
            "fundamental": self._extract_fundamental_score(fundamental),
            "sentiment": self._extract_sentiment_score(sentiment),
        }

        # Single action formula shared with the ReAct report path
        # (ReportService.derive_recommendation): fund 45% + tech 30% +
        # sentiment 15% + risk 10% renormalized over the dimensions that
        # actually have data, action bands and confidence included.
        # The old private weights (0.30/0.40/0.15 + multiplicative risk
        # penalty) are retired — two formulas meant two different
        # recommendations for the same data.
        recommendation = derive_recommendation(
            symbol,
            fundamental,
            technical,
            sentiment,
            risk,
            dimension_weights=dimension_weights,
            lang=lang,
        )
        action = recommendation["action"]
        confidence = recommendation["confidence"]
        final_score = recommendation["composite_score"]

        # Get position size
        position_size = (
            self._calculate_position_size(final_score, risk.get("position_recommendation", {}), technical)
            if final_score is not None else None
        )

        # Get entry/exit points (direction-aware: a sell mirrors the shape)
        price_targets = self._calculate_price_targets(technical, risk, action) if final_score is not None else {}

        # Canonical composite reasoning from the shared formula.
        rationale = recommendation["reasoning"]

        return {
            "symbol": symbol,
            "action": action,
            "decision_status": "insufficient_data" if final_score is None else "assessed",
            "confidence": confidence,
            "score": final_score,
            "component_scores": scores,
            "position_size": position_size,
            "price_targets": price_targets,
            "rationale": rationale,
            # Shared generators (app/analysis/regime.py) — the ReAct derived
            # recommendations emit the same warnings, so both decision
            # surfaces speak with one voice.
            "warnings": (decision_warnings(action, risk, confidence) if final_score is not None else [])
            + regime_warnings(action, market_regime)
            + option_regime_warnings(action, option_implied),
        }

    def _extract_technical_score(self, technical: dict) -> float | None:
        """Extract technical analysis score (-100 to 100).

        Args:
            technical: Technical analysis results

        Returns:
            Technical score, or None when the block is missing or carries
            no numeric score — absent evidence is not a neutral vote
            downstream (IC attribution drops the symbol from that
            dimension's cross-section).
        """
        if not technical:
            return None

        sentiment = technical.get("sentiment", {})
        # ``.get(key, default)`` returns None when the key exists with a
        # None value — degraded technical blocks carry exactly that shape.
        score = sentiment.get("score")
        return score if isinstance(score, int | float) else None

    def _extract_fundamental_score(self, fundamental: dict) -> float | None:
        """Extract fundamental analysis score (0 to 100).

        Args:
            fundamental: Fundamental analysis results

        Returns:
            Fundamental score converted to -100 to 100 scale, or None when
            the block is missing or carries no numeric score — a coerced
            0.0 would be replayed by IC attribution as a measured neutral
            sample for a symbol that never had fundamentals.
        """
        if not fundamental:
            return None

        overall = fundamental.get("overall_score", {})
        # A null overall score (insufficient-data blocks emit ``score: null``)
        # is missing evidence, not a number — .get's default only fires when
        # the key is absent. Found by the post-deploy smoke run: the old
        # ``or 50``-style read crashed the whole decision on (None - 50).
        score = overall.get("score")
        if not isinstance(score, int | float):
            return None

        # Convert 0-100 to -50 to 50 scale
        return (score - 50) * 2

    def _extract_sentiment_score(self, sentiment: dict) -> float | None:
        """Extract sentiment score (-100 to 100).

        Args:
            sentiment: Sentiment analysis results

        Returns:
            Sentiment score, or None when the block is missing or carries
            no numeric score — same honest-refusal contract as the other
            extractors.
        """
        if not sentiment:
            return None

        # Same None-tolerant contract as the other extractors.
        score = sentiment.get("score")
        return score if isinstance(score, int | float) else None

    def _calculate_position_size(
        self, score: float, risk_rec: dict, technical: dict | None = None
    ) -> dict[str, float]:
        """Calculate recommended position size.

        Volatility-first: when ATR% is available, size = risk budget /
        stop distance (2xATR), so every position risks the same portfolio
        slice regardless of how choppy the stock is. Without ATR (spot-only
        symbols, degraded runs) the conviction bands below apply.

        Args:
            score: Decision score
            risk_rec: Risk recommendation
            technical: Per-symbol technical analysis (indicators.atr_pct)

        Returns:
            Position size details
        """
        atr_pct = (technical or {}).get("indicators", {}).get("atr_pct")
        vol_size = atr_position_size(atr_pct)

        if vol_size is not None:
            base_size = vol_size
            rationale = (
                f"Volatility-sized: {RISK_BUDGET_PCT:g}% portfolio risk over a "
                f"{STOP_MULTIPLE:g}xATR stop (ATR {atr_pct:.2f}%/day)"
            )
        else:
            # Base position size from conviction. Zero-evidence runs carry a
            # None composite — no conviction to size on, so the floor applies.
            abs_score = abs(score) if isinstance(score, int | float) else 0
            if abs_score >= 50:
                base_size = 20  # 20% of portfolio max
            elif abs_score >= 25:
                base_size = 15
            elif abs_score >= 10:
                base_size = 10
            else:
                base_size = 5
            rationale = f"Based on conviction ({abs_score:.0f}/100) and risk limits"

        # Cap by risk recommendation. Degraded risk payloads can carry an
        # explicit None — .get's default only fires when the key is absent.
        max_from_risk = risk_rec.get("max_position_size")
        if not isinstance(max_from_risk, int | float):
            max_from_risk = 10
        final_size = min(base_size, max_from_risk)

        return {
            "percentage_of_portfolio": final_size,
            "sizing_rationale": rationale,
        }

    def _calculate_price_targets(
        self, technical: dict, risk: dict, action: str = "buy"
    ) -> dict[str, Any]:
        """Calculate entry, stop loss, and take profit targets.

        Args:
            technical: Technical analysis
            risk: Risk assessment
            action: Decision direction — a sell mirrors the long shape
                (profit below the price, invalidation stop above it);
                buy/hold keep the holder's long-shaped levels

        Returns:
            Price targets
        """
        targets = {}

        # Get current price and levels
        current_price = technical.get("current_price")
        support = technical.get("support", {})
        resistance = technical.get("resistance", {})

        if current_price:
            targets["current"] = current_price

            # Entry zones — only when the levels actually bracket the price
            # (s1 below, r1 above). A support printing above the price or a
            # resistance below it (gaps, stale pivots) makes one bound
            # incoherent; omit the zone rather than publish a buy range that
            # starts or ends on the wrong side of the entry.
            r1 = resistance.get("r1")
            s1 = support.get("s1")

            if r1 and s1 and s1 < current_price < r1:
                # The zone is the two bracketing levels only. An "ideal"
                # used to ride here as a verbatim copy of the current
                # price — a derived-sounding name over targets.current's
                # value (which rides the same dict). Nothing rendered it;
                # the honest band names only what it derives.
                targets["entry_zone"] = {
                    "lower": s1,
                    "upper": r1,
                }

            # Direction-aware stop/profit pair. Both sides anchor on the
            # price levels first, then fall back to the risk engine's
            # percentage, the sizing convention (STOP_MULTIPLE x ATR on the
            # invalidation side), or a ten-percent conventional move. Every
            # published pair satisfies stop-on-the-loss-side,
            # profit-on-the-gain-side of the current price.
            sl_pct = risk.get("position_recommendation", {}).get("stop_loss_percentage")
            atr_pct = (technical.get("indicators") or {}).get("atr_pct")
            atr_usable = isinstance(atr_pct, int | float) and atr_pct > 0

            if action == "sell":
                # Mirror image: profit just above support, invalidation
                # just above resistance. The s1 anchor needs a minimal +2%
                # downside to be worth taking.
                if s1 and s1 * 1.02 <= current_price * 0.98:
                    targets["take_profit"] = s1 * 1.02  # Just above support
                else:
                    targets["take_profit"] = current_price * 0.9  # 10% downside
                if sl_pct:
                    targets["stop_loss"] = current_price * (1 + sl_pct / 100)
                elif r1 and r1 * 1.02 > current_price:
                    targets["stop_loss"] = r1 * 1.02  # Just above resistance
                elif atr_usable:
                    targets["stop_loss"] = current_price * (1 + STOP_MULTIPLE * atr_pct / 100)
            else:
                if sl_pct:
                    targets["stop_loss"] = current_price * (1 - sl_pct / 100)
                elif s1 and s1 * 0.98 < current_price:
                    targets["stop_loss"] = s1 * 0.98  # 2% below support
                elif atr_usable:
                    targets["stop_loss"] = current_price * (1 - STOP_MULTIPLE * atr_pct / 100)

                # Take profit. The r1 anchor holds only when "just below
                # resistance" still clears a minimal +2% gain over the
                # entry — with price pressing resistance (600519: r1 +0.2%
                # over price) r1*0.98 lands BELOW the current price, a
                # guaranteed-loss "profit" target.
                if r1 and r1 * 0.98 >= current_price * 1.02:
                    targets["take_profit"] = r1 * 0.98  # Just below resistance
                else:
                    targets["take_profit"] = current_price * 1.1  # 10% gain

        return targets

    def _create_portfolio_summary(self, decisions: dict) -> dict[str, Any]:
        """Create portfolio-level summary.

        Args:
            decisions: Decisions by symbol

        Returns:
            Portfolio summary
        """
        if not decisions:
            return {}

        assessed = [d for d in decisions.values() if d.get("decision_status") not in {"insufficient_data", "risk_limited"}]
        actions = [d["action"] for d in assessed]
        confidences = [d["confidence"] for d in assessed if isinstance(d.get("confidence"), int | float)]

        return {
            "total_symbols": len(decisions),
            "buy_recommendations": actions.count("buy")
            + actions.count("strong_buy")
            + actions.count("moderate_buy") + actions.count("add"),
            "sell_recommendations": actions.count("sell")
            + actions.count("strong_sell")
            + actions.count("moderate_sell") + actions.count("reduce"),
            "hold_recommendations": actions.count("hold"),
            "insufficient_data": sum(d.get("decision_status") == "insufficient_data" for d in decisions.values()),
            "risk_limited": sum(d.get("decision_status") == "risk_limited" for d in decisions.values()),
            "avg_confidence": sum(confidences) / len(confidences) if confidences else None,
        }

    async def _llm_decision_synthesis(
        self,
        decisions: dict,
        market_regime: dict | None = None,
        option_implied: dict | None = None,
        financial_data: dict | None = None,
    ) -> dict[str, str]:
        """Use LLM to synthesize decisions.

        Args:
            decisions: Decisions by symbol
            market_regime: Benchmark regime block (iteration 76) — context
                for the narrative, never an input to any score
            option_implied: Option-implied regime block (iteration 155) —
                same annotation-only context contract
            financial_data: Data-layer financials (iteration 241) — only its
                catalyst window (nearest event + recent EPS surprises) joins
                the narrative, same annotation-only contract

        Returns:
            LLM synthesis
        """
        try:
            # Prepare summary. Zero-evidence runs carry score=None — render
            # it as "n/a" instead of letting {None:.0f} raise and swallow
            # the whole synthesis into the except branch.
            summary_parts = []
            for symbol, decision in decisions.items():
                score = decision["score"]
                score_str = f"{score:.0f}" if isinstance(score, int | float) else "n/a"
                summary_parts.append(
                    f"{symbol}: {decision['action']} "
                    f"(confidence: {decision['confidence']:.0%}, "
                    f"score: {score_str})"
                )

            context_parts = [
                line
                for line in (
                    _market_context_line(market_regime),
                    option_context_line(option_implied),
                    catalyst_context_line(
                        financial_data, list(decisions) if financial_data else []
                    ),
                )
                if line
            ]
            if context_parts:
                # _market_context_line ends with its own period; the
                # semicolon join supersedes it. Only non-final parts are
                # stripped, so a single-line block stays byte-identical.
                head = [p[:-1] if p.endswith(".") else p for p in context_parts[:-1]]
                context_block = f"{'; '.join(head + [context_parts[-1]])}\n\n"
            else:
                context_block = ""

            prompt = f"""Synthesize these investment decisions into a brief portfolio summary:

{chr(10).join(summary_parts)}

{context_block}Provide:
1. Overall portfolio strategy (2-3 sentences)
2. Top pick and reasoning
3. Main risks to watch

Keep it concise and actionable. Frame the strategy in the market and catalyst context above when provided; name the nearest catalyst date when one is listed.

{OUTPUT_LANGUAGE_RULE}"""

            response = await self.invoke_llm(prompt)

            return {
                "synthesis": response[:1200],
                "top_pick": max(
                    decisions.items(),
                    key=lambda item: (
                        item[1]["score"]
                        if isinstance(item[1]["score"], int | float)
                        else -float("inf")
                    ),
                )[0],
            }

        except Exception as e:
            logger.error(f"LLM decision synthesis failed: {e}")
            return {}


_TREND_WORDS = {"bull": "an uptrend", "bear": "a downtrend", "neutral": "a range"}
_VOL_WORDS = {"elevated": "elevated", "calm": "calm", "normal": "normal"}


def _market_context_line(regime: dict | None) -> str | None:
    """One-line market context for the synthesis prompt; None when unknown.

    Reads the iteration-76 regime block (annotation-only). Narrative
    context for the LLM — deliberately NOT an input to any score,
    weight, or position size.
    """
    if not isinstance(regime, dict) or regime.get("status") != "ok":
        return None
    parts: list[str] = []
    trend = regime.get("trend")
    if trend in _TREND_WORDS:
        vs_sma = regime.get("price_vs_sma200")
        detail = (
            f" ({vs_sma:+.1%} vs its 200-day average)" if isinstance(vs_sma, int | float) else ""
        )
        parts.append(f"the benchmark is in {_TREND_WORDS[trend]}{detail}")
    vol = regime.get("volatility_regime")
    if vol in _VOL_WORDS:
        ratio = regime.get("vol_ratio_20d_vs_full")
        detail = (
            f" (recent volatility {ratio:.1f}x the full-window level)"
            if isinstance(ratio, int | float)
            else ""
        )
        parts.append(f"volatility is {vol}{detail}")
    drawdown = regime.get("drawdown_from_52w_high")
    if isinstance(drawdown, int | float):
        parts.append(f"{abs(drawdown):.1%} below its 52-week high")
    if not parts:
        return None
    return (
        f"Market context: benchmark series over {regime.get('bars', '?')} bars — "
        + "; ".join(parts)
        + "."
    )
