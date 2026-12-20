"""Decision-layer IC replay over stored history (offline, injected fetcher)."""

from __future__ import annotations

import json
from time import monotonic
from typing import Any

import pandas as pd
import pytest

import app.services.ic_service as ic_service_module
from app.analysis.ic import DECISION_FORMULA_VERSION, newey_west_t_stat
from app.services.ic_service import (
    REPLAY_SERIES_TTL,
    evaluate_confidence_calibration,
    evaluate_decision_ic,
    evaluate_ic_decay,
)
from app.storage.database import AnalysisRecord

pytestmark = pytest.mark.asyncio


def _bdates(n: int) -> list[str]:
    return [d.strftime("%Y-%m-%d") for d in pd.bdate_range(end="2026-09-24", periods=n)]


def _two_phase_closes(
    dates: list[str], idx1: int, rate1: float, idx2: int | None = None, rate2: float = 0.0
) -> list[float]:
    """Flat 100 until idx1, grows at rate1/bar until idx2, then at rate2/bar —
    the ordering of forward returns can differ across epochs."""
    price = 100.0
    closes: list[float] = []
    for i in range(len(dates)):
        if idx2 is not None and i > idx2:
            price *= 1 + rate2
        elif i > idx1:
            price *= 1 + rate1
        closes.append(round(price, 6))
    return closes


def _record(thread_id: str, created_at: str, scored: dict[str, float | None]) -> AnalysisRecord:
    decisions = {
        symbol: {"symbol": symbol, "action": "hold", "score": score}
        for symbol, score in scored.items()
    }
    return AnalysisRecord(
        thread_id=thread_id,
        symbols="[]",
        query="q",
        status="completed",
        result=json.dumps({"decision": {"decisions": decisions}}),
        created_at=created_at,
        updated_at=created_at,
        execution_time=0.0,
    )


def _fetcher(series: dict[str, tuple[list[str], list[float]]], calls: list[str] | None = None):
    async def fetch(symbol: str) -> dict[str, Any] | None:
        if calls is not None:
            calls.append(symbol)
        pair = series.get(symbol)
        if pair is None:
            return None
        return {"dates": pair[0], "close": pair[1]}

    return fetch


def _claim_record(
    thread_id: str, created_at: str, actions: dict[str, tuple[str, float]]
) -> AnalysisRecord:
    decisions = {
        symbol: {"symbol": symbol, "action": action, "confidence": confidence}
        for symbol, (action, confidence) in actions.items()
    }
    return AnalysisRecord(
        thread_id=thread_id,
        symbols="[]",
        query="q",
        status="completed",
        result=json.dumps({"decision": {"decisions": decisions}}),
        created_at=created_at,
        updated_at=created_at,
        execution_time=0.0,
    )


class TestEvaluateDecisionIC:
    async def test_perfectly_ordered_run_scores_ic_one(self) -> None:
        dates = _bdates(300)
        run_idx = 239  # 60 mature bars after the run date
        series = {
            sym: (dates, _two_phase_closes(dates, run_idx, rate))
            for sym, rate in zip("ABCD", (0.001, 0.002, 0.003, 0.004))
        }
        record = _record(
            "t1", f"{dates[run_idx]}T10:00:00", dict(zip("ABCD", (20.0, 40.0, 60.0, 80.0)))
        )
        result = await evaluate_decision_ic(
            horizon_bars=20, records=[record], fetch_history=_fetcher(series)
        )
        assert result["status"] == "ok"
        assert result["runs_evaluated"] == 1
        assert result["ic_mean"] == 1.0
        assert result["per_run"][0]["ic"] == 1.0
        assert result["per_run"][0]["symbols"] == 4
        # A single run has a mean but no estimable dispersion.
        assert result["icir"] is None

    async def test_two_runs_aggregate_with_one_symbol_fetch_each(self) -> None:
        dates = _bdates(300)
        idx1, idx2 = 200, 239  # run1's 20-bar window matures before run2 starts
        calls: list[str] = []
        series = {}
        for sym, (r1, r2) in zip(
            "ABCD", ((0.001, 0.004), (0.002, 0.003), (0.003, 0.002), (0.004, 0.001))
        ):
            series[sym] = (dates, _two_phase_closes(dates, idx1, r1, idx2, r2))
        scored = dict(zip("ABCD", (20.0, 40.0, 60.0, 80.0)))
        records = [
            _record("t1", f"{dates[idx1]}T10:00:00", scored),
            _record("t2", f"{dates[idx2]}T10:00:00", scored),
        ]
        result = await evaluate_decision_ic(
            horizon_bars=20, records=records, fetch_history=_fetcher(series, calls)
        )
        assert result["status"] == "ok"
        # Epoch 1 aligned with the scores, epoch 2 reversed: ics = {+1, -1}.
        assert sorted(r["ic"] for r in result["per_run"]) == [-1.0, 1.0]
        assert result["runs"] == 2
        assert result["ic_mean"] == 0.0
        assert result["icir"] == 0.0
        # The full history is fetched once per symbol regardless of run count.
        assert sorted(calls) == ["A", "B", "C", "D"]

    async def test_payload_reports_newey_west_t(self) -> None:
        # Three runs whose windows straddle the epoch flip asymmetrically
        # (run2's window sees 15 epoch-1 bars then 5 epoch-2 bars) ->
        # ics = [+1, +1, -1]. The raw t assumes i.i.d. per-run ICs; the
        # Newey-West t (lag = horizon-1, capped at n-2) prices the
        # autocorrelation that overlapping forward windows — exactly what
        # the daily scheduler will feed this chain — introduce.
        dates = _bdates(300)
        idx1, flip, idx3 = 180, 215, 240
        series = {}
        for sym, (r1, r2) in zip(
            "ABCD", ((0.001, 0.004), (0.002, 0.003), (0.003, 0.002), (0.004, 0.001))
        ):
            series[sym] = (dates, _two_phase_closes(dates, idx1, r1, flip, r2))
        scored = dict(zip("ABCD", (20.0, 40.0, 60.0, 80.0)))
        records = [
            _record("t1", f"{dates[idx1]}T10:00:00", scored),
            _record("t2", f"{dates[200]}T10:00:00", scored),
            _record("t3", f"{dates[idx3]}T10:00:00", scored),
        ]
        result = await evaluate_decision_ic(
            horizon_bars=20, records=records, fetch_history=_fetcher(series)
        )
        assert result["status"] == "ok"
        assert result["runs_evaluated"] == 3
        ics = [run["ic"] for run in result["per_run"]]
        assert sorted(ics) == [-1.0, 1.0, 1.0]
        assert isinstance(result["t_stat_nw"], float)
        # The service feeds the replay's own IC series (in run order) to the
        # NW seam with the daily-sampling lag bound.
        assert result["t_stat_nw"] == pytest.approx(newey_west_t_stat(ics, lags=19), abs=1e-4)

    async def test_immature_run_is_pending_not_evaluated(self) -> None:
        dates = _bdates(300)
        run_date = dates[-2]  # one bar of forward data — window of 20 cannot mature
        series = {sym: (dates, _two_phase_closes(dates, len(dates) - 2, 0.001)) for sym in "ABC"}
        record = _record("t3", f"{run_date}T10:00:00", dict(zip("ABC", (20.0, 50.0, 80.0))))
        result = await evaluate_decision_ic(
            horizon_bars=20, records=[record], fetch_history=_fetcher(series)
        )
        assert result["runs_pending_maturity"] == 1
        assert result["runs_evaluated"] == 0
        assert result["status"] == "insufficient_history"

    async def test_dead_symbol_shrinks_the_cross_section(self) -> None:
        dates = _bdates(300)
        run_idx = 250
        # Only A and B have retrievable history; C's fetch returns None.
        series = {
            sym: (dates, _two_phase_closes(dates, run_idx, rate))
            for sym, rate in zip("AB", (0.001, 0.002))
        }
        record = _record("t4", f"{dates[run_idx]}T10:00:00", dict(zip("ABC", (20.0, 50.0, 80.0))))
        result = await evaluate_decision_ic(
            horizon_bars=20, records=[record], fetch_history=_fetcher(series)
        )
        # Two survivors cannot form a rank correlation — the run is skipped,
        # never evaluated on a silently truncated cross-section.
        assert result["runs_skipped"] == 1
        assert result["runs_evaluated"] == 0
        assert result["status"] == "insufficient_history"

    async def test_unparseable_result_is_skipped(self) -> None:
        record = AnalysisRecord(
            thread_id="t5",
            symbols="[]",
            query="q",
            status="completed",
            result="not-json",
            created_at="2026-01-15T10:00:00",
            updated_at="2026-01-15T10:00:00",
            execution_time=0.0,
        )
        result = await evaluate_decision_ic(
            horizon_bars=20, records=[record], fetch_history=_fetcher({})
        )
        assert result["runs_skipped"] == 1
        assert result["status"] == "insufficient_history"

    async def test_horizon_must_be_positive(self) -> None:
        with pytest.raises(ValueError, match="horizon"):
            await evaluate_decision_ic(horizon_bars=0, records=[], fetch_history=_fetcher({}))

    async def test_dimension_attribution_splits_aligned_and_inverted(self) -> None:
        dates = _bdates(300)
        run_idx = 239
        series = {
            sym: (dates, _two_phase_closes(dates, run_idx, rate))
            for sym, rate in zip("ABCD", (0.001, 0.002, 0.003, 0.004))
        }
        scored = dict(zip("ABCD", (20.0, 42.0, 61.0, 83.0)))
        decisions = {
            sym: {
                "symbol": sym,
                "action": "hold",
                "score": score,
                "component_scores": {
                    "technical": score,  # aligned with the forward ordering
                    "fundamental": 100.0 - score,  # inverted
                    "sentiment": 50.0,  # rank-constant -> refused
                },
            }
            for sym, score in scored.items()
        }
        record = AnalysisRecord(
            thread_id="t6",
            symbols="[]",
            query="q",
            status="completed",
            result=json.dumps({"decision": {"decisions": decisions}}),
            created_at=f"{dates[run_idx]}T10:00:00",
            updated_at=f"{dates[run_idx]}T10:00:00",
            execution_time=0.0,
        )
        result = await evaluate_decision_ic(
            horizon_bars=20, records=[record], fetch_history=_fetcher(series)
        )
        dimensions = result["dimensions"]
        assert dimensions["technical"]["ic_mean"] == 1.0
        assert dimensions["fundamental"]["ic_mean"] == -1.0
        # Rank-constant input is refused rather than fabricated as zero —
        # the dimension simply never accumulates an IC.
        assert "sentiment" not in dimensions

    async def test_dimensions_absent_for_legacy_runs(self) -> None:
        # Records stored before component tracking have no component_scores;
        # the composite IC still evaluates, dimensions stay empty.
        dates = _bdates(300)
        run_idx = 239
        series = {
            sym: (dates, _two_phase_closes(dates, run_idx, rate))
            for sym, rate in zip("ABCD", (0.001, 0.002, 0.003, 0.004))
        }
        record = _record(
            "t7", f"{dates[run_idx]}T10:00:00", dict(zip("ABCD", (20.0, 40.0, 60.0, 80.0)))
        )
        result = await evaluate_decision_ic(
            horizon_bars=20, records=[record], fetch_history=_fetcher(series)
        )
        assert result["status"] == "ok"
        assert result["dimensions"] == {}

    async def test_decay_maturity_is_per_horizon(self) -> None:
        dates = _bdates(300)
        run_idx = 245  # 54 mature bars after the run date
        series = {
            sym: (dates, _two_phase_closes(dates, run_idx, rate))
            for sym, rate in zip("ABCD", (0.001, 0.002, 0.003, 0.004))
        }
        record = _record(
            "t8", f"{dates[run_idx]}T10:00:00", dict(zip("ABCD", (20.0, 40.0, 60.0, 80.0)))
        )
        result = await evaluate_ic_decay(
            horizons=[5, 10, 60], records=[record], fetch_history=_fetcher(series)
        )
        points = {p["horizon_bars"]: p for p in result["horizons"]}
        # 5 and 10 bars mature; 60 does not — the same run is evaluated at
        # short horizons and pending at the long one.
        assert points[5]["status"] == "ok"
        assert points[5]["ic_mean"] == 1.0
        assert points[10]["status"] == "ok"
        assert points[60]["runs_pending_maturity"] == 1
        assert points[60]["status"] == "insufficient_history"
        assert result["status"] == "ok"

    async def test_decay_fetches_each_symbol_once_across_horizons(self) -> None:
        dates = _bdates(300)
        run_idx = 239
        calls: list[str] = []
        series = {
            sym: (dates, _two_phase_closes(dates, run_idx, rate))
            for sym, rate in zip("ABCD", (0.001, 0.002, 0.003, 0.004))
        }
        record = _record(
            "t9", f"{dates[run_idx]}T10:00:00", dict(zip("ABCD", (20.0, 40.0, 60.0, 80.0)))
        )
        await evaluate_ic_decay(
            horizons=[5, 10, 20, 60],
            records=[record],
            fetch_history=_fetcher(series, calls),
        )
        # One pass, one fetch per unique symbol — regardless of horizon count.
        assert sorted(calls) == ["A", "B", "C", "D"]

    async def test_decay_points_carry_newey_west_t(self) -> None:
        # Four daily-spaced runs inside one growth epoch, three with ascending
        # scores and one flipped — dispersion is real (±1 ICs), so both the
        # raw and the Newey-West t are estimable. The pin locks the wire
        # contract the decay chips color by: each horizon's point carries
        # t_stat_nw computed from that window's own per-run IC sequence with
        # lags = horizon - 1 (the daily-sampling overlap bound).
        dates = _bdates(300)
        series = {
            sym: (dates, _two_phase_closes(dates, 0, rate))
            for sym, rate in zip("ABCD", (0.001, 0.002, 0.003, 0.004))
        }
        records = []
        for k, run_idx in enumerate((218, 225, 232, 239)):
            scored = dict(zip("ABCD", (20.0, 40.0, 60.0, 80.0)))
            if k == 2:  # one flipped run keeps mean and dispersion both nonzero
                scored = dict(zip("ABCD", (80.0, 60.0, 40.0, 20.0)))
            records.append(_record(f"t-d{k}", f"{dates[run_idx]}T10:00:00", scored))
        result = await evaluate_ic_decay(
            horizons=[5, 10, 20], records=records, fetch_history=_fetcher(series)
        )
        points = {p["horizon_bars"]: p for p in result["horizons"]}
        assert points[10]["status"] == "ok"
        ics = [run["ic"] for run in points[10]["per_run"]]
        assert len(ics) == 4
        assert points[10]["t_stat"] is not None
        assert points[10]["t_stat_nw"] == pytest.approx(newey_west_t_stat(ics, lags=9), abs=1e-4)
        # The two bases genuinely differ on overlapping windows — pinning the
        # difference keeps the frontend's NW preference honest, not cosmetic.
        assert points[10]["t_stat_nw"] != pytest.approx(points[10]["t_stat"], abs=1e-6)

    async def test_decay_rejects_invalid_horizons(self) -> None:
        with pytest.raises(ValueError, match="horizons"):
            await evaluate_ic_decay(horizons=[], records=[], fetch_history=_fetcher({}))
        with pytest.raises(ValueError, match="horizons"):
            await evaluate_ic_decay(horizons=[0, 20], records=[], fetch_history=_fetcher({}))
        with pytest.raises(ValueError, match="horizons"):
            await evaluate_ic_decay(
                horizons=[5, 10, 20, 60, 120, 200, 250],
                records=[],
                fetch_history=_fetcher({}),
            )


class TestConfidenceCalibration:
    async def test_all_correct_buys_hand_computed(self) -> None:
        dates = _bdates(300)
        run_idx = 239
        series = {
            sym: (dates, _two_phase_closes(dates, run_idx, rate))
            for sym, rate in zip("AB", (0.001, 0.002))
        }
        record = _claim_record(
            "c1", f"{dates[run_idx]}T10:00:00", {"A": ("buy", 0.8), "B": ("buy", 0.6)}
        )
        result = await evaluate_confidence_calibration(
            horizon_bars=20, records=[record], fetch_history=_fetcher(series)
        )
        assert result["status"] == "ok"
        assert result["predictions"] == 2
        assert result["runs_evaluated"] == 1
        assert result["base_rate"] == 1.0
        # (1-0.8)^2 + (1-0.6)^2 = 0.04 + 0.16, over 2 -> 0.1
        assert result["brier_score"] == 0.1
        # Constant outcomes: the base-rate forecaster is unbeatable there,
        # so skill is undefined rather than infinite.
        assert result["brier_skill_score"] is None
        assert result["avg_confidence"] == 0.7

    async def test_mixed_directions_hand_computed(self) -> None:
        dates = _bdates(300)
        run_idx = 239
        # Both series rise: the buy claim is vindicated, the sell claim fails.
        series = {
            sym: (dates, _two_phase_closes(dates, run_idx, rate))
            for sym, rate in zip("AB", (0.001, 0.002))
        }
        record = _claim_record(
            "c2", f"{dates[run_idx]}T10:00:00", {"A": ("buy", 0.8), "B": ("sell", 0.7)}
        )
        result = await evaluate_confidence_calibration(
            horizon_bars=20, records=[record], fetch_history=_fetcher(series)
        )
        assert result["base_rate"] == 0.5
        # (1-0.8)^2 + (0-0.7)^2 = 0.04 + 0.49, over 2 -> 0.265
        assert result["brier_score"] == 0.265
        # 1 - 0.265/0.25 = -0.06: worse than always guessing the base rate.
        assert result["brier_skill_score"] == -0.06
        buckets = {b["bin_low"]: b for b in result["reliability"]}
        assert buckets[0.6]["empirical_rate"] == 0.0  # the failed sell
        assert buckets[0.8]["empirical_rate"] == 1.0  # the vindicated buy

    async def test_single_symbol_claim_evaluates_without_cross_section(self) -> None:
        # The IC replay needs >= 3 symbols to rank; a single directional
        # claim is one probabilistic prediction and calibrates on its own.
        dates = _bdates(300)
        run_idx = 239
        series = {"A": (dates, _two_phase_closes(dates, run_idx, 0.001))}
        record = _claim_record("c3", f"{dates[run_idx]}T10:00:00", {"A": ("buy", 0.75)})
        result = await evaluate_confidence_calibration(
            horizon_bars=20, records=[record], fetch_history=_fetcher(series)
        )
        assert result["status"] == "ok"
        assert result["predictions"] == 1
        assert result["runs_evaluated"] == 1

    async def test_hold_only_run_makes_no_claims(self) -> None:
        dates = _bdates(300)
        run_idx = 239
        series = {"A": (dates, _two_phase_closes(dates, run_idx, 0.001))}
        record = _claim_record("c4", f"{dates[run_idx]}T10:00:00", {"A": ("hold", 0.9)})
        result = await evaluate_confidence_calibration(
            horizon_bars=20, records=[record], fetch_history=_fetcher(series)
        )
        assert result["status"] == "insufficient_history"
        assert result["predictions"] == 0
        assert result["runs_skipped"] == 1

    async def test_immature_claim_is_pending(self) -> None:
        dates = _bdates(300)
        run_date = dates[-2]  # one bar of forward data — 20-bar window cannot mature
        series = {"A": (dates, _two_phase_closes(dates, len(dates) - 2, 0.001))}
        record = _claim_record("c5", f"{run_date}T10:00:00", {"A": ("buy", 0.8)})
        result = await evaluate_confidence_calibration(
            horizon_bars=20, records=[record], fetch_history=_fetcher(series)
        )
        assert result["status"] == "insufficient_history"
        assert result["runs_pending_maturity"] == 1
        assert result["predictions"] == 0

    async def test_dead_symbol_claim_drops_out(self) -> None:
        dates = _bdates(300)
        record = _claim_record("c6", f"{dates[239]}T10:00:00", {"A": ("buy", 0.8)})
        result = await evaluate_confidence_calibration(
            horizon_bars=20, records=[record], fetch_history=_fetcher({})
        )
        assert result["status"] == "insufficient_history"
        assert result["runs_skipped"] == 1
        assert result["predictions"] == 0

    async def test_horizon_must_be_positive(self) -> None:
        with pytest.raises(ValueError, match="horizon"):
            await evaluate_confidence_calibration(
                horizon_bars=0, records=[], fetch_history=_fetcher({})
            )

    async def test_duplicate_stored_run_claims_count_once(self) -> None:
        dates = _bdates(300)
        run_idx = 239
        series = {
            sym: (dates, _two_phase_closes(dates, run_idx, rate))
            for sym, rate in zip("AB", (0.001, 0.002))
        }
        actions = {"A": ("buy", 0.8), "B": ("buy", 0.6)}
        # A re-submitted request stores the same date and the same claims
        # under a new thread: one measurement, not two — the Brier score
        # and the reliability curve must not see the same claims twice.
        records = [
            _claim_record("c7", f"{dates[run_idx]}T10:00:00", actions),
            _claim_record("c8", f"{dates[run_idx]}T14:00:00", actions),
        ]
        result = await evaluate_confidence_calibration(
            horizon_bars=20, records=records, fetch_history=_fetcher(series)
        )
        assert result["status"] == "ok"
        assert result["runs_evaluated"] == 1
        assert result["runs_duplicate"] == 1
        assert result["predictions"] == 2  # each claim scored once, not 4
        assert result["brier_score"] == 0.1  # the hand-computed single-record value

    async def test_same_claims_different_day_are_distinct_evidence(self) -> None:
        dates = _bdates(300)
        run_idx = 239
        series = {
            sym: (dates, _two_phase_closes(dates, run_idx, rate))
            for sym, rate in zip("AB", (0.001, 0.002))
        }
        actions = {"A": ("buy", 0.8), "B": ("buy", 0.6)}
        records = [
            _claim_record("c9", f"{dates[run_idx]}T10:00:00", actions),
            _claim_record("c10", f"{dates[run_idx + 1]}T10:00:00", actions),
        ]
        result = await evaluate_confidence_calibration(
            horizon_bars=20, records=records, fetch_history=_fetcher(series)
        )
        assert result["runs_evaluated"] == 2
        assert result["runs_duplicate"] == 0
        assert result["predictions"] == 4


class TestReplayIntegrity:
    """Defenses from the 2026-09-26 review: duplicate stored requests are
    one IC sample regardless of record count, records predating the fetched
    history never score, and a missing dimension is never measured as a
    zero-score sample."""

    async def test_duplicate_records_collapse_to_one_sample(self) -> None:
        dates = _bdates(300)
        run_idx = 239
        series = {
            sym: (dates, _two_phase_closes(dates, run_idx, rate))
            for sym, rate in zip("ABCD", (0.001, 0.002, 0.003, 0.004))
        }
        scored = dict(zip("ABCD", (20.0, 40.0, 60.0, 80.0)))
        # 12 stored copies of the same run (same date, same decisions) —
        # one measured sample, not twelve: the t-statistic and the
        # adaptation run-gates must key off effective samples.
        records = [_record(f"t{i}", f"{dates[run_idx]}T10:00:00", scored) for i in range(12)]
        result = await evaluate_decision_ic(
            horizon_bars=20, records=records, fetch_history=_fetcher(series)
        )
        assert result["status"] == "ok"
        assert result["runs_evaluated"] == 1
        assert result["runs_duplicate"] == 11
        assert result["icir"] is None  # one effective run: no dispersion
        assert len(result["per_run"]) == 1

    async def test_distinct_dates_or_decisions_both_count(self) -> None:
        # The dedup key is (date, decisions content): a different date or a
        # genuinely different cross-section is separate evidence.
        dates = _bdates(300)
        idx1, idx2 = 200, 239
        series = {
            sym: (dates, _two_phase_closes(dates, idx1, rate))
            for sym, rate in zip("ABCD", (0.001, 0.002, 0.003, 0.004))
        }
        scored = dict(zip("ABCD", (20.0, 40.0, 60.0, 80.0)))
        same_date_newer_view = {**scored, "D": 85.0}
        records = [
            _record("t1", f"{dates[idx1]}T10:00:00", scored),
            _record("t2", f"{dates[idx2]}T10:00:00", scored),
            _record("t3", f"{dates[idx1]}T18:00:00", same_date_newer_view),
        ]
        result = await evaluate_decision_ic(
            horizon_bars=20, records=records, fetch_history=_fetcher(series)
        )
        assert result["runs_evaluated"] == 3
        assert result["runs_duplicate"] == 0
        assert result["runs"] == 3

    async def test_duplicate_inflation_cannot_flip_the_weights_to_adaptive(self) -> None:
        # Review repro (P2#6): replaying two measured days' evidence 8 times
        # each used to multiply every dimension's run count past the
        # MIN_ADAPT_RUNS gate. Effective samples must govern.
        records, series = _qualifying_evidence()
        components = {
            "fundamental": {"A": 10.0, "B": 50.0, "C": 90.0},
            "technical": {"A": 20.0, "B": 50.0, "C": 80.0},
            "sentiment": {"A": 90.0, "B": 50.0, "C": 10.0},
        }
        duplicated = [
            _component_record(
                f"dup{day}-{copy}",
                records[day].created_at,
                {"A": 20.0, "B": 50.0, "C": 80.0},
                components,
            )
            for day in (0, 1)
            for copy in range(8)
        ]
        weights, provenance = await ic_service_module.get_adaptive_dimension_weights(
            records=duplicated, fetch_history=_fetcher(series)
        )
        assert weights == dict(ic_service_module.STATIC_DIMENSION_WEIGHTS)
        assert provenance["mode"] == "static"
        assert "2 runs < 12" in provenance["reason"]
        assert provenance["runs_evaluated"] == 2

    async def test_record_predating_series_is_skipped_not_scored(self) -> None:
        # Review repro (P2#9): bisect_left on a pre-history date lands on
        # bar 0, so a LATER bar posed as the entry price and the uncovered
        # run scored IC=1 with status=ok.
        dates = _bdates(100)  # begins ~May 2026; the record predates it
        series = {
            sym: (dates, _two_phase_closes(dates, 0, rate))
            for sym, rate in zip("ABC", (0.001, 0.002, 0.003))
        }
        record = _record("pre", "2026-01-05T10:00:00", dict(zip("ABC", (20.0, 50.0, 80.0))))
        result = await evaluate_decision_ic(
            horizon_bars=20, records=[record], fetch_history=_fetcher(series)
        )
        assert result["status"] == "insufficient_history"
        assert result["runs_evaluated"] == 0
        assert result["runs_skipped"] == 1

    async def test_calibration_record_predating_series_makes_no_predictions(self) -> None:
        dates = _bdates(100)
        series = {"A": (dates, _two_phase_closes(dates, 0, 0.01))}
        record = _claim_record("cpre", "2026-01-05T10:00:00", {"A": ("buy", 0.8)})
        result = await evaluate_confidence_calibration(
            horizon_bars=20, records=[record], fetch_history=_fetcher(series)
        )
        assert result["status"] == "insufficient_history"
        assert result["predictions"] == 0
        assert result["runs_skipped"] == 1

    async def test_weekend_run_date_within_coverage_uses_next_bar(self) -> None:
        # A record dated on a non-trading day INSIDE the coverage span still
        # enters at the next bar — the gate rejects only pre-history dates.
        dates = _bdates(300)
        run_idx = 239
        series = {
            sym: (dates, _two_phase_closes(dates, run_idx, rate))
            for sym, rate in zip("ABCD", (0.001, 0.002, 0.003, 0.004))
        }
        gap_ts = pd.Timestamp(dates[run_idx])
        while True:
            gap_ts += pd.Timedelta(days=1)
            gap = gap_ts.strftime("%Y-%m-%d")
            if gap not in dates:
                break
        record = _record("gap", f"{gap}T10:00:00", dict(zip("ABCD", (20.0, 40.0, 60.0, 80.0))))
        result = await evaluate_decision_ic(
            horizon_bars=20, records=[record], fetch_history=_fetcher(series)
        )
        assert result["status"] == "ok"
        assert result["runs_evaluated"] == 1

    async def test_missing_dimension_never_becomes_a_zero_ic_sample(self, monkeypatch) -> None:
        # Review repro (P1-4): the decision agent coerced a missing
        # fundamental to 0.0, so the replay measured {-60, +60, 0} as three
        # real samples — IC on two valid observations. The stored None must
        # keep the symbol out of that dimension's cross-section entirely.
        from app.agents.decision_agent import DecisionMakingAgent

        async def static_provider(**kwargs):
            from app.analysis.ic import STATIC_DIMENSION_WEIGHTS

            return dict(STATIC_DIMENSION_WEIGHTS), {
                "mode": "static",
                "weights": dict(STATIC_DIMENSION_WEIGHTS),
            }

        monkeypatch.setattr(ic_service_module, "get_adaptive_dimension_weights", static_provider)

        agent = DecisionMakingAgent("test-decision")
        agent.llm = None
        decisions = {}
        for symbol, fund_score in (("A", 20.0), ("B", 80.0), ("C", None)):
            fundamental = {"overall_score": {"score": fund_score}} if fund_score is not None else {}
            decisions[symbol] = await agent._make_decision(
                symbol,
                {"sentiment": {"score": 0}},
                fundamental,
                {"score": 0},
                {},
            )
        dates = _bdates(300)
        series = {
            sym: (dates, _two_phase_closes(dates, 239, rate))
            for sym, rate in zip("ABC", (0.001, 0.002, 0.003))
        }
        record = AnalysisRecord(
            thread_id="t-none",
            symbols="[]",
            query="q",
            status="completed",
            result=json.dumps({"decision": {"decisions": decisions}}),
            created_at=f"{dates[239]}T10:00:00",
            updated_at=f"{dates[239]}T10:00:00",
            execution_time=0.0,
        )
        result = await evaluate_decision_ic(
            horizon_bars=20, records=[record], fetch_history=_fetcher(series)
        )
        assert result["status"] == "ok"  # the composite still ranks 3 symbols
        # Only two symbols had fundamentals: the dimension refuses (2 <
        # MIN_IC_SYMBOLS) instead of scoring the coerced zero.
        assert result["dimensions"].get("fundamental") is None


class TestReplaySeriesCache:
    """Production-path caching over the shared fetcher — daily data needs
    no per-view freshness, but failures must never be remembered."""

    @pytest.fixture(autouse=True)
    def _clean_cache(self):
        ic_service_module._replay_cache.clear()
        yield
        ic_service_module._replay_cache.clear()

    async def test_second_call_hits_the_cache(self, monkeypatch) -> None:
        calls: list[tuple[str, str]] = []

        async def fake_fetch(symbol: str, period: str) -> dict[str, Any]:
            calls.append((symbol, period))
            return {"dates": ["2026-01-01"], "close": [100.0]}

        monkeypatch.setattr(ic_service_module, "fetch_historical", fake_fetch)
        first = await ic_service_module._cached_default_fetch("AAPL")
        second = await ic_service_module._cached_default_fetch("AAPL")
        assert first is second  # same object — a hit, not a refetch
        assert calls == [("AAPL", "5y")]

    async def test_expired_entry_refetches(self, monkeypatch) -> None:
        calls: list[str] = []

        async def fake_fetch(symbol: str, period: str) -> dict[str, Any]:
            calls.append(symbol)
            return {"dates": ["2026-01-01"], "close": [100.0]}

        monkeypatch.setattr(ic_service_module, "fetch_historical", fake_fetch)
        ic_service_module._replay_cache["AAPL"] = (
            monotonic() - (REPLAY_SERIES_TTL + 1),
            {"dates": ["2025-01-01"], "close": [50.0]},
        )
        data = await ic_service_module._cached_default_fetch("AAPL")
        assert calls == ["AAPL"]  # stale entry discarded, refetched
        assert data["dates"] == ["2026-01-01"]

    async def test_failure_is_never_cached(self, monkeypatch) -> None:
        calls: list[str] = []

        async def fake_fetch(symbol: str, period: str) -> dict[str, Any] | None:
            calls.append(symbol)
            return None

        monkeypatch.setattr(ic_service_module, "fetch_historical", fake_fetch)
        assert await ic_service_module._cached_default_fetch("AAPL") is None
        assert await ic_service_module._cached_default_fetch("AAPL") is None
        # A transient outage must not poison 30 minutes of replays.
        assert calls == ["AAPL", "AAPL"]
        assert "AAPL" not in ic_service_module._replay_cache

    async def test_injected_fetchers_bypass_the_cache(self) -> None:
        # records provided + no fetcher -> pass-through default; the caching
        # path engages only on the production (DB) branch, so test doubles
        # can never leak results across tests through the global cache.
        records, fetcher = ic_service_module._resolve_inputs([], 10, None)
        assert records == []
        assert fetcher is not ic_service_module._cached_default_fetch


def _component_record(
    thread_id: str,
    created_at: str,
    scored: dict[str, float],
    components: dict[str, dict[str, float]],
    *,
    formula_version: str | None = DECISION_FORMULA_VERSION,
) -> AnalysisRecord:
    """A record whose decisions carry ``component_scores`` — the per-dimension
    IC replay has something to attribute when the history looks like this.

    ``formula_version`` stamps the decision block (the pipeline shape);
    ``None`` emulates a run recorded before version stamping existed."""
    decisions = {
        symbol: {
            "symbol": symbol,
            "action": "hold",
            "score": score,
            "component_scores": {dim: vals[symbol] for dim, vals in components.items()},
        }
        for symbol, score in scored.items()
    }
    decision_block: dict[str, Any] = {"decisions": decisions}
    if formula_version is not None:
        decision_block["formula_version"] = formula_version
    return AnalysisRecord(
        thread_id=thread_id,
        symbols="[]",
        query="q",
        status="completed",
        result=json.dumps({"decision": decision_block}),
        created_at=created_at,
        updated_at=created_at,
        execution_time=0.0,
    )


def _qualifying_evidence() -> tuple[list[AnalysisRecord], dict[str, Any]]:
    """16 matured 3-symbol runs where fundamental/technical rank-order the
    forward returns and sentiment anti-ranks them.

    Every dimension collects 16 evaluated ICs (>= MIN_ADAPT_RUNS) with a
    dispersion estimate, so the adaptation gates open: the provider must
    leave the static blend and move toward the measured targets.
    """
    dates = _bdates(300)
    series = {
        "A": (dates, _two_phase_closes(dates, 50, 0.001)),
        "B": (dates, _two_phase_closes(dates, 50, 0.002)),
        "C": (dates, _two_phase_closes(dates, 50, 0.003)),
    }
    components = {
        "fundamental": {"A": 10.0, "B": 50.0, "C": 90.0},
        "technical": {"A": 20.0, "B": 50.0, "C": 80.0},
        "sentiment": {"A": 90.0, "B": 50.0, "C": 10.0},
    }
    records = [
        _component_record(
            f"t{i}",
            f"{dates[100 + i]}T10:00:00",
            {"A": 20.0, "B": 50.0, "C": 80.0},
            components,
        )
        for i in range(16)
    ]
    return records, series


class TestAdaptiveWeightsProvider:
    """get_adaptive_dimension_weights: cached, gated, never a pipeline risk.

    The provider is the async boundary between IC evidence and the decision
    layer. These tests pin the operational contract: injected inputs
    recompute in isolation, the production path caches for 30 min, the
    kill-switch and any evidence failure degrade to the static blend with
    the reason recorded.
    """

    @pytest.fixture(autouse=True)
    def _clean_caches(self):
        ic_service_module._weights_cache = None
        ic_service_module._replay_cache.clear()
        yield
        ic_service_module._weights_cache = None
        ic_service_module._replay_cache.clear()

    def _patch_production_history(self, monkeypatch, records, series) -> list[str]:
        """Point the production path (DB + shared fetcher) at test doubles."""
        db_calls: list[str] = []

        class _StubDB:
            def list_records(self, *, status: str, limit: int) -> list[AnalysisRecord]:
                db_calls.append("db")
                return records

        async def fake_fetch(symbol: str, period: str) -> dict[str, Any]:
            dates, closes = series[symbol]
            return {"dates": dates, "close": closes}

        monkeypatch.setattr(ic_service_module, "get_database", lambda: _StubDB())
        monkeypatch.setattr(ic_service_module, "fetch_historical", fake_fetch)
        return db_calls

    async def test_full_loop_adapts_weights_from_injected_history(self) -> None:
        records, series = _qualifying_evidence()

        weights, provenance = await ic_service_module.get_adaptive_dimension_weights(
            records=records, fetch_history=_fetcher(series)
        )

        assert provenance["mode"] == "adaptive"
        # targets (0.5, 0.5, 0) with lambda = 16/40 = 0.4 blended onto the
        # static shares -> (0.45, 0.36, 0.09); no bound is hit.
        assert weights == pytest.approx({"fundamental": 0.45, "technical": 0.36, "sentiment": 0.09})
        assert provenance["lambda"] == 0.4
        assert provenance["horizon_bars"] == 20
        assert provenance["runs_evaluated"] == 16
        assert provenance["per_dimension"]["sentiment"]["ic_mean"] == pytest.approx(-1.0)
        # Injected inputs must never touch the production cache.
        assert ic_service_module._weights_cache is None

    async def test_production_path_caches_and_reuses(self, monkeypatch) -> None:
        records, series = _qualifying_evidence()
        self._patch_production_history(monkeypatch, records, series)

        first = await ic_service_module.get_adaptive_dimension_weights()
        second = await ic_service_module.get_adaptive_dimension_weights()

        assert first is second  # tuple identity — a cache hit, not a recompute
        assert first[1]["mode"] == "adaptive"

    async def test_expired_weights_cache_refetches(self, monkeypatch) -> None:
        records, series = _qualifying_evidence()
        db_calls = self._patch_production_history(monkeypatch, records, series)

        ic_service_module._weights_cache = (
            monotonic() - (ic_service_module.WEIGHTS_EVIDENCE_TTL + 1),
            (dict(ic_service_module.STATIC_DIMENSION_WEIGHTS), {"mode": "static"}),
        )
        _, provenance = await ic_service_module.get_adaptive_dimension_weights()

        assert provenance["mode"] == "adaptive"  # stale entry discarded, recomputed
        assert db_calls == ["db"]

    async def test_disabled_flag_keeps_the_static_blend(self, monkeypatch) -> None:
        from app.config import settings

        monkeypatch.setattr(settings, "ic_adaptive_weights_enabled", False)
        # The flag short-circuits before any DB/fetch access — no other
        # patching needed, and none may be required for the test to pass.
        weights, provenance = await ic_service_module.get_adaptive_dimension_weights()

        assert weights == dict(ic_service_module.STATIC_DIMENSION_WEIGHTS)
        assert provenance["mode"] == "static"
        assert "disabled" in provenance["reason"]

    async def test_evidence_failure_degrades_to_static(self, monkeypatch) -> None:
        class _ExplodingDB:
            def list_records(self, *, status: str, limit: int) -> list[AnalysisRecord]:
                raise RuntimeError("history unavailable")

        monkeypatch.setattr(ic_service_module, "get_database", lambda: _ExplodingDB())

        weights, provenance = await ic_service_module.get_adaptive_dimension_weights()

        assert weights == dict(ic_service_module.STATIC_DIMENSION_WEIGHTS)
        assert provenance["mode"] == "static"
        assert "evidence unavailable (RuntimeError)" in provenance["reason"]

    async def test_peek_sees_only_a_warm_unexpired_cache(self, monkeypatch) -> None:
        assert ic_service_module.peek_dimension_weights() is None  # cold

        records, series = _qualifying_evidence()
        self._patch_production_history(monkeypatch, records, series)
        await ic_service_module.get_adaptive_dimension_weights()

        snapshot = ic_service_module.peek_dimension_weights()
        assert snapshot is not None
        weights, provenance = snapshot
        assert provenance["mode"] == "adaptive"
        assert weights["sentiment"] < ic_service_module.STATIC_DIMENSION_WEIGHTS["sentiment"]

        # Expiry applies to the peek too — a stale snapshot is not evidence.
        stale = (monotonic() - (ic_service_module.WEIGHTS_EVIDENCE_TTL + 1), snapshot)
        ic_service_module._weights_cache = stale
        assert ic_service_module.peek_dimension_weights() is None

    async def test_other_stamped_version_does_not_change_cold_weights(self, monkeypatch) -> None:
        from app.config import settings

        records, series = _qualifying_evidence()
        other = []
        for record in records:
            payload = json.loads(record.result)
            payload["decision"]["formula_version"] = "decision-v0-test"
            for decision in payload["decision"]["decisions"].values():
                decision["component_scores"] = {
                    key: 100 - value for key, value in decision["component_scores"].items()
                }
            other.append(AnalysisRecord(
                thread_id="old-" + record.thread_id, created_at=record.created_at,
                status="completed", result=json.dumps(payload),
            ))
        monkeypatch.setattr(settings, "ic_adaptive_weights_enabled", True)
        self._patch_production_history(monkeypatch, records, series)
        assert ic_service_module.peek_dimension_weights() is None
        baseline = await ic_service_module.get_adaptive_dimension_weights()
        assert ic_service_module.peek_dimension_weights() == baseline
        ic_service_module._weights_cache = None
        self._patch_production_history(monkeypatch, records + other, series)
        assert ic_service_module.peek_dimension_weights() is None
        mixed = await ic_service_module.get_adaptive_dimension_weights()
        assert mixed == baseline
        assert ic_service_module.peek_dimension_weights() == baseline

    async def test_unstamped_history_degrades_to_static(self) -> None:
        # Runs recorded before version stamping carry no formula_version —
        # the provider excludes them all, no dimension has a summary, and
        # the honest refusal is the static blend (never adaptation on
        # evidence produced by an unknown predecessor formula).
        records, series = _qualifying_evidence()
        unstamped = [
            _component_record(
                r.thread_id,
                r.created_at,
                {"A": 20.0, "B": 50.0, "C": 80.0},
                {
                    "fundamental": {"A": 10.0, "B": 50.0, "C": 90.0},
                    "technical": {"A": 20.0, "B": 50.0, "C": 80.0},
                    "sentiment": {"A": 90.0, "B": 50.0, "C": 10.0},
                },
                formula_version=None,
            )
            for r in records
        ]

        weights, provenance = await ic_service_module.get_adaptive_dimension_weights(
            records=unstamped, fetch_history=_fetcher(series)
        )

        assert weights == dict(ic_service_module.STATIC_DIMENSION_WEIGHTS)
        assert provenance["mode"] == "static"
        assert "no summary" in provenance["reason"]
        assert provenance["runs_evaluated"] == 0
        # The provenance still names the vintage the provider trains on.
        assert provenance["formula_version"] == DECISION_FORMULA_VERSION

    async def test_mixed_vintage_history_adapts_on_stamped_runs_only(self) -> None:
        # Half the history is pre-stamping legacy: those runs must drop out
        # of the evidence (8 runs < the 12-run gate), while the stamped half
        # is still what the blend would have trained on — exclusion, never
        # contamination.
        records, series = _qualifying_evidence()
        components = {
            "fundamental": {"A": 10.0, "B": 50.0, "C": 90.0},
            "technical": {"A": 20.0, "B": 50.0, "C": 80.0},
            "sentiment": {"A": 90.0, "B": 50.0, "C": 10.0},
        }
        mixed = [
            _component_record(
                r.thread_id,
                r.created_at,
                {"A": 20.0, "B": 50.0, "C": 80.0},
                components,
                formula_version=DECISION_FORMULA_VERSION if i % 2 == 0 else None,
            )
            for i, r in enumerate(records)
        ]

        weights, provenance = await ic_service_module.get_adaptive_dimension_weights(
            records=mixed, fetch_history=_fetcher(series)
        )

        assert weights == dict(ic_service_module.STATIC_DIMENSION_WEIGHTS)
        assert provenance["mode"] == "static"
        assert "8 runs < 12" in provenance["reason"]
        assert provenance["runs_evaluated"] == 8

        # The same mixed history stays whole for the display view (no
        # version filter): every qualifying run counts there.
        display = await evaluate_decision_ic(records=mixed, fetch_history=_fetcher(series))
        assert display["runs_evaluated"] == 16
        assert display["runs_other_vintage"] == 0
