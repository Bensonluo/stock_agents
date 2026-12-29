"""Decision-layer IC evaluation over stored analysis history.

Closes the loop between "what the agent recommended" and "what actually
happened": completed runs are replayed from SQLite, their per-symbol
composite scores are rank-correlated (Spearman IC) against realized
forward returns over a fixed bar horizon, and the per-run ICs aggregate
into ICIR with a t-statistic.

The replay core is horizon-generic: one pass over the records computes
entry bars once and evaluates every requested horizon against the same
fetched series, so the decay curve (IC as the forward window lengthens)
costs no extra network work. Price history is fetched once per unique
symbol per call, and the production path sits on a 30-min service cache
(``_cached_default_fetch``) — daily data needs no per-view freshness.
Injected fetchers bypass that cache and keep the service testable offline.
"""

from __future__ import annotations

import hashlib
import json
from bisect import bisect_left
from collections.abc import Awaitable, Callable
from math import isfinite, sqrt
from statistics import fmean, stdev
from time import monotonic
from typing import Any

from app.analysis.forecast_calibration import (
    brier_score,
    brier_skill_score,
    claim_action_kind,
    claim_correct,
    claim_direction,
    directional_claims,
    reliability_curve,
)
from app.analysis.ic import (
    DECISION_FORMULA_VERSION,
    MIN_IC_RUNS,
    MIN_IC_SYMBOLS,
    STATIC_DIMENSION_WEIGHTS,
    adaptive_dimension_weights,
    conflicting_decision_symbols,
    decision_dimension_scores,
    decision_entries,
    decision_formula_version,
    decision_scores,
    ic_summary,
    information_coefficient,
    invalid_composite_score,
    newey_west_t_stat,
    regime_trend_of_result,
)
from app.services.research.report_access import completed_history
from app.storage.database import AnalysisRecord, get_database
from app.tools.data.fetcher import fetch_historical
from app.utils.logging import get_logger

logger = get_logger(__name__)

# Runs older than the fetched window simply have no entry bar — they fall
# out of the cross-section rather than corrupting it. 5y comfortably covers
# a research history that itself began in 2026.
IC_HISTORY_PERIOD = "5y"

# Decay-curve defaults (trading bars): one week to one quarter of holding.
DEFAULT_DECAY_HORIZONS = (5, 10, 20, 60)
MAX_DECAY_HORIZONS = 6
MAX_HORIZON_BARS = 250

CAVEAT = (
    "Historical runs were produced by evolving decision formulas; "
    "legacy replay aggregates across vintages and execution paths using the "
    "task creation date, not the report visibility time. Pipeline ranking scores "
    "can be internal and need not have appeared in the report."
)

CALIBRATION_CAVEAT = (
    CAVEAT + " Confidence is a heuristic composite, not a fitted probability; "
    "Brier here measures how far it is from behaving like one."
)

PORTFOLIO_CAVEAT = (
    CAVEAT + " Excess is gross of costs, taxes and slippage, measured on daily "
    "closes against an equal-weight whole-cross-section baseline; it prices "
    "the ranking, not a tradable strategy. Overlapping daily forward windows "
    "make i.i.d. t-statistics overstate significance; the Newey-West t "
    "prices that overlap."
)

# Replay price fetches are evaluation reads of daily data. The shared
# fetcher's 60s TTL is a freshness budget for live analysis; applying it
# here would refetch every symbol's 5y history on each panel view (the
# quality card alone fires three replay endpoints). Cache at the service
# layer instead. Failures are never cached — a transient fetch outage
# must not poison 30 minutes of replays.
REPLAY_SERIES_TTL = 1800.0
_replay_cache: dict[str, tuple[float, dict[str, Any] | None]] = {}

HistoryFetcher = Callable[[str], Awaitable[dict[str, Any] | None]]

# Per-horizon replay accumulators.
_Bucket = dict[str, Any]


def _new_bucket() -> _Bucket:
    return {
        "evaluated": [],
        "pending": 0,
        "skipped": 0,
        "vintage_excluded": 0,
        "duplicates": 0,
        "dimension_ics": {},
    }


def _decision_source(record: AnalysisRecord, result: dict[str, Any]) -> str:
    if record.thread_id.startswith("daily-"):
        return "daily"
    snapshot = result.get("decision_snapshot")
    source = snapshot.get("source") if isinstance(snapshot, dict) else None
    if source in ("react", "pipeline"):
        return source
    if record.thread_id.startswith("react-"):
        return "react"
    return "unknown"


def _decisions_fingerprint(
    result: dict[str, Any], run_date: str, *, source: str | None = None
) -> str | None:
    """Stable (date, decisions-content) key for duplicate detection.

    A re-submitted request stores a new record carrying the same date and
    the same per-symbol decisions; replaying every stored copy would count
    the same measured evidence many times — inflating run counts past the
    adaptation gates and the t-statistic. ``None`` when the decisions
    block cannot be serialized (defensive: stored results are JSON
    already); callers treat that as unique.
    """
    # Hash the same normalized claims used by replay. Exclude narrative copy,
    # which may vary between retries without changing the measured decision.
    entries = decision_entries(result)
    if not entries:
        return None
    keys = ("action", "confidence", "score", "composite_score", "component_scores")
    decisions = {
        symbol: {key: decision[key] for key in keys if key in decision}
        for symbol, decision in entries
    }
    snapshot = result.get("decision_snapshot")
    if source is None:
        source = snapshot.get("source") if isinstance(snapshot, dict) else None
    try:
        blob = json.dumps(
            {
                "decisions": decisions,
                "ranking_scores": decision_scores(result),
                "dimension_scores": decision_dimension_scores(result),
                "source": source,
                "formula_version": decision_formula_version(result),
            },
            sort_keys=True, separators=(",", ":"), default=str,
        )
    except (TypeError, ValueError):
        return None
    return f"{run_date}:{hashlib.sha256(blob.encode()).hexdigest()}"


async def _cached_default_fetch(symbol: str) -> dict[str, Any] | None:
    """Production fetch path: 30-min service cache over the shared fetcher.

    Injected fetchers (tests) never pass through here — a global cache over
    test doubles would leak results across tests. Only successful fetches
    are cached; ``None`` retries on the next call.
    """
    now = monotonic()
    hit = _replay_cache.get(symbol)
    if hit is not None and now - hit[0] < REPLAY_SERIES_TTL:
        return hit[1]
    data = await fetch_historical(symbol, IC_HISTORY_PERIOD)
    if data is not None:
        _replay_cache[symbol] = (now, data)
    return data


def _resolve_inputs(
    records: list[AnalysisRecord] | None,
    limit: int,
    fetch_history: HistoryFetcher | None,
) -> tuple[list[AnalysisRecord], HistoryFetcher]:
    if records is None:
        records = completed_history(get_database(), limit)
        fetch_history = _cached_default_fetch
    elif fetch_history is None:
        # Pre-fetched records but no fetcher (offline tests): keep the
        # pass-through default rather than the caching path.
        async def _default_fetch(symbol: str) -> dict[str, Any] | None:
            return await fetch_historical(symbol, IC_HISTORY_PERIOD)

        fetch_history = _default_fetch
    return records, fetch_history


async def _replay(
    horizons: list[int],
    records: list[AnalysisRecord],
    fetch_history: HistoryFetcher,
    *,
    formula_version: str | None = None,
) -> dict[int, _Bucket]:
    """One pass over records; every horizon evaluated against the same series.

    A run newer than a series' last bar, or whose forward window has not
    matured at a given horizon, counts as pending at that horizon — maturity
    is a per-horizon judgement, not a run-level one.

    Duplicate stored requests (same date + same decisions content) collapse
    to one measured sample; the extra records tally per-bucket as
    ``duplicates`` so the effective sample count — what feeds ic.py's
    t-statistic and the adaptation run-gates — reflects distinct evidence.

    ``formula_version`` gates which runs enter the evaluation at all:
    ``None`` keeps every vintage (the display view), a string counts
    same-vintage runs only (the weights feedback edge). Excluded runs tally
    per-bucket as ``vintage_excluded`` rather than silently shrinking the
    record count.
    """
    buckets: dict[int, _Bucket] = {h: _new_bucket() for h in horizons}
    series_cache: dict[str, tuple[list[str], list[float]] | None] = {}
    seen_samples: set[str] = set()

    async def _series(symbol: str) -> tuple[list[str], list[float]] | None:
        if symbol not in series_cache:
            try:
                data = await fetch_history(symbol)
            except Exception as e:  # noqa: BLE001 - one dead symbol must not sink the run
                logger.warning(f"[ic] history fetch failed for {symbol}: {e}")
                data = None
            series_cache[symbol] = (
                (list(data["dates"]), [float(c) for c in data["close"]])
                if data and data.get("dates") and data.get("close")
                else None
            )
        return series_cache[symbol]

    for record in records:
        try:
            result = json.loads(record.result) if record.result else None
        except (json.JSONDecodeError, TypeError):
            result = None
        if not isinstance(result, dict):
            for bucket in buckets.values():
                bucket["skipped"] += 1
            continue

        # Vintage gate: evidence produced by a different decision formula
        # (or by none — runs recorded before stamping) trains a different
        # blend. Only callers calibrating the live formula pass a version.
        if formula_version is not None and decision_formula_version(result) != formula_version:
            for bucket in buckets.values():
                bucket["vintage_excluded"] += 1
            continue

        scores = decision_scores(result)
        dimensions = decision_dimension_scores(result)
        # Regime label for the conditional views — computed once per record,
        # horizon-independent like the entry bar. None = never measured, which
        # the regime-conditional IC bins apart from every measured regime.
        regime_trend = regime_trend_of_result(result)
        run_date = (record.created_at or "")[:10]
        if len(scores) < MIN_IC_SYMBOLS or not run_date:
            for bucket in buckets.values():
                bucket["skipped"] += 1
            continue

        # Duplicate defense: same date + same decisions content is one
        # measured sample no matter how many stored records carry it.
        fingerprint = _decisions_fingerprint(
            result, run_date, source=_decision_source(record, result)
        )
        if fingerprint is not None:
            if fingerprint in seen_samples:
                for bucket in buckets.values():
                    bucket["duplicates"] += 1
                continue
            seen_samples.add(fingerprint)

        # Entry bar per symbol is horizon-independent — compute once.
        no_entry_bar = False
        entries: dict[str, tuple[int, list[float]]] = {}
        for symbol in scores:
            series = await _series(symbol)
            if series is None:
                continue  # no data at all — the symbol drops out of the cross-section
            dates, closes = series
            if run_date < dates[0]:
                # Record predates the fetched window: bar 0 would be a LATER
                # bar posing as the entry price. The symbol drops out of the
                # cross-section — same skip semantics as no data at all.
                continue
            entry_i = bisect_left(dates, run_date)
            if entry_i >= len(dates):
                no_entry_bar = True  # run is newer than the series' last bar
                continue
            entries[symbol] = (entry_i, closes)

        for horizon, bucket in buckets.items():
            forward: dict[str, float] = {}
            run_pending = no_entry_bar
            for symbol, (entry_i, closes) in entries.items():
                exit_i = entry_i + horizon
                if exit_i >= len(closes):
                    run_pending = True  # forward window not mature yet
                    continue
                entry, exit_price = closes[entry_i], closes[exit_i]
                if entry > 0 and exit_price > 0:
                    forward[symbol] = exit_price / entry - 1

            ic = information_coefficient(scores, forward)
            if ic is None:
                if run_pending and len(forward) < MIN_IC_SYMBOLS:
                    bucket["pending"] += 1
                else:
                    bucket["skipped"] += 1
                continue

            bucket["evaluated"].append(
                {
                    "thread_id": record.thread_id,
                    "date": run_date,
                    "symbols": len(forward),
                    "ic": ic,
                    "regime_trend": regime_trend,
                    # The measured cross-section (score + forward return per
                    # symbol) the top-k portfolio view acts on. Internal-only
                    # key: _bucket_payload strips it from the API's per_run
                    # rows so IC responses stay lean.
                    "legs": [
                        {"symbol": s, "score": scores[s], "forward": f} for s, f in forward.items()
                    ],
                }
            )

            # Dimension attribution over the same forward returns — which of
            # technical / fundamental / sentiment actually carries the ranking.
            for dimension, dim_scores in dimensions.items():
                dim_ic = information_coefficient(dim_scores, forward)
                if dim_ic is not None:
                    bucket["dimension_ics"].setdefault(dimension, []).append(dim_ic)

    return buckets


def _bucket_payload(
    bucket: _Bucket,
    horizon_bars: int,
    records_examined: int,
    *,
    with_dimensions: bool,
) -> dict[str, Any]:
    # Lag bound for the Newey-West overlap correction: consecutive daily runs
    # share all but one bar of the forward window, so horizon-1 is the
    # daily-sampling autocorrelation bound (sparse runs shrink the
    # correction toward zero — they do not overlap).
    nw_lags = horizon_bars - 1
    summary = ic_summary([run["ic"] for run in bucket["evaluated"]], nw_lags=nw_lags)
    payload: dict[str, Any] = {
        "method": "spearman_rank_ic",
        "horizon_bars": horizon_bars,
        "records_examined": records_examined,
        "runs_evaluated": len(bucket["evaluated"]),
        "runs_pending_maturity": bucket["pending"],
        "runs_skipped": bucket["skipped"],
        "runs_other_vintage": bucket["vintage_excluded"],
        "runs_duplicate": bucket["duplicates"],
        "per_run": [
            {k: v for k, v in run.items() if k != "legs"} for run in bucket["evaluated"][-20:]
        ],
    }
    if with_dimensions:
        payload["dimensions"] = {
            dimension: ic_summary(ics, nw_lags=nw_lags) if ics else None
            for dimension, ics in sorted(bucket["dimension_ics"].items())
        }
    payload["caveat"] = CAVEAT
    if summary is not None:
        payload.update(summary)
        payload["status"] = "ok"
    else:
        payload["status"] = "insufficient_history"
    return payload


async def evaluate_decision_ic(
    *,
    horizon_bars: int = 20,
    limit: int = 200,
    records: list[AnalysisRecord] | None = None,
    fetch_history: HistoryFetcher | None = None,
    formula_version: str | None = None,
) -> dict[str, Any]:
    """Rank IC / ICIR of decision-layer scores against realized returns.

    Args:
        horizon_bars: forward window in trading bars (matches the calibration
            module's convention).
        limit: how many completed records to examine, newest first.
        records: pre-fetched records (tests); defaults to the history DB.
        fetch_history: injectable ``{symbol -> dates/close}`` provider.
        formula_version: count same-vintage runs only (records stamped with
            a different decision-formula version — or none — tally as
            ``runs_other_vintage``). ``None`` keeps every vintage: the
            display view, where the cross-vintage caveat applies.

    Returns:
        Aggregated IC block; ``status="insufficient_history"`` when too few
        runs are mature enough to evaluate — never a fabricated number.
    """
    if horizon_bars <= 0:
        raise ValueError("horizon_bars must be positive")

    records, fetch_history = _resolve_inputs(records, limit, fetch_history)
    bucket = (
        await _replay([horizon_bars], records, fetch_history, formula_version=formula_version)
    )[horizon_bars]
    return _bucket_payload(bucket, horizon_bars, len(records), with_dimensions=True)


def _normalize_horizons(horizons: list[int] | tuple[int, ...]) -> list[int]:
    unique = sorted({int(h) for h in horizons})
    if not unique or any(h < 1 or h > MAX_HORIZON_BARS for h in unique):
        raise ValueError(f"horizons must be 1-{MAX_HORIZON_BARS} trading bars")
    if len(unique) > MAX_DECAY_HORIZONS:
        raise ValueError(f"at most {MAX_DECAY_HORIZONS} horizons supported")
    return unique


async def evaluate_ic_decay(
    *,
    horizons: list[int] | tuple[int, ...] = DEFAULT_DECAY_HORIZONS,
    limit: int = 200,
    records: list[AnalysisRecord] | None = None,
    fetch_history: HistoryFetcher | None = None,
) -> dict[str, Any]:
    """IC at multiple forward windows — the signal's decay curve.

    One replay pass evaluates every horizon against the same per-symbol
    series (one network fetch per unique symbol, regardless of horizon
    count). Each horizon is judged independently for maturity: a run mature
    at 5 bars may still be pending at 60. The curve answers "how long does
    the ranking actually persist" — the signal's natural holding period.
    """
    horizons = _normalize_horizons(horizons)
    records, fetch_history = _resolve_inputs(records, limit, fetch_history)
    buckets = await _replay(horizons, records, fetch_history)

    points = [_bucket_payload(buckets[h], h, len(records), with_dimensions=False) for h in horizons]
    return {
        "method": "spearman_rank_ic_decay",
        "horizons": points,
        "status": "ok" if any(p["status"] == "ok" for p in points) else ("insufficient_history"),
        "caveat": CAVEAT,
    }


# Fixed bin order for the regime-conditional view. "unknown" holds runs whose
# regime was never measured — reported beside the measured bins so the split
# of evidence is visible, never silently mixed into a measured regime.
REGIME_BINS = ("bull", "bear", "neutral", "unknown")

REGIME_CAVEAT = (
    "Regime labels come from each run's benchmark classification at decision "
    "time; runs recorded before regime tracking (or with degraded benchmarks) "
    "bin as unknown. Thin per-regime bins are reported as insufficient rather "
    "than aggregated away."
)


async def evaluate_regime_conditional_ic(
    *,
    horizon_bars: int = 20,
    limit: int = 200,
    records: list[AnalysisRecord] | None = None,
    fetch_history: HistoryFetcher | None = None,
) -> dict[str, Any]:
    """IC per market-regime bin — does ranking skill depend on the regime?

    One replay pass (same series cache and maturity discipline as the
    aggregate view); the evaluated runs are then grouped by the regime trend
    they were made under. A bin needs ``MIN_IC_RUNS`` evaluated runs to be
    ``ok`` — a single run in one regime keeps its mean but is not confirmed
    evidence. Unlabeled runs bin as ``unknown`` rather than contaminating a
    measured regime.
    """
    if horizon_bars <= 0:
        raise ValueError("horizon_bars must be positive")

    records, fetch_history = _resolve_inputs(records, limit, fetch_history)
    bucket = (await _replay([horizon_bars], records, fetch_history))[horizon_bars]

    grouped: dict[str, list[float]] = {name: [] for name in REGIME_BINS}
    for run in bucket["evaluated"]:
        trend = run.get("regime_trend")
        grouped[trend if trend in REGIME_BINS else "unknown"].append(run["ic"])

    regimes: dict[str, Any] = {}
    any_ok = False
    for name in REGIME_BINS:
        ics = grouped[name]
        # Same overlap-corrected lag bound as the aggregate view.
        summary = ic_summary(ics, nw_lags=horizon_bars - 1)
        entry: dict[str, Any] = {"runs": len(ics)}
        if summary is not None:
            entry.update(summary)
            if len(ics) >= MIN_IC_RUNS:
                entry["status"] = "ok"
                any_ok = True
            else:
                entry["status"] = "insufficient_history"
        else:
            entry["status"] = "insufficient_history"
        regimes[name] = entry

    return {
        "method": "spearman_rank_ic_by_regime",
        "horizon_bars": horizon_bars,
        "records_examined": len(records),
        "runs_evaluated": len(bucket["evaluated"]),
        "runs_pending_maturity": bucket["pending"],
        "runs_skipped": bucket["skipped"],
        "runs_duplicate": bucket["duplicates"],
        "regimes": regimes,
        "status": "ok" if any_ok else "insufficient_history",
        "caveat": CAVEAT,
        "regime_caveat": REGIME_CAVEAT,
    }


def _calibration_reconciliation(
    counts: dict[str, int], records_examined: int, evaluated: int, pending: int,
    skipped: int, duplicate: int, other_vintage: int = 0,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Candidates are examined claims less duplicate-record and duplicate-claim entries.

    Excluded claims are all remaining reason counters, including conflicts;
    duplicates are disclosed separately and are not members of the candidate set.
    """
    candidates = counts["examined"] - counts["duplicate_record"] - counts["duplicate_claim"]
    excluded = sum(
        value for key, value in counts.items()
        if key not in {"examined", "evaluated", "pending_maturity", "duplicate_record", "duplicate_claim"}
    )
    counted = counts["evaluated"]
    claim_pending = counts["pending_maturity"]
    claims = {
        "candidates": candidates, "counted": counted, "pending_maturity": claim_pending,
        "excluded": excluded, "balanced": counted + claim_pending + excluded == candidates,
    }
    runs = {
        "records_examined": records_examined, "evaluated": evaluated, "pending": pending,
        "skipped": skipped, "duplicate": duplicate, "other_vintage": other_vintage,
        "balanced": evaluated + pending + skipped + duplicate + other_vintage == records_examined,
    }
    return claims, runs


async def evaluate_confidence_calibration(
    *,
    horizon_bars: int = 20,
    limit: int = 200,
    records: list[AnalysisRecord] | None = None,
    fetch_history: HistoryFetcher | None = None,
    deduplicate_by_claim: bool = False,
) -> dict[str, Any]:
    """Calibrate decision-layer confidence against realized outcomes.

    A sibling of the IC replay with different unit of analysis: the IC
    needs a cross-section (>= MIN_IC_SYMBOLS symbols to rank), while a
    single directional claim is calibratable on its own — one symbol's
    "buy at 0.8" is one probabilistic prediction, mature or not. Each
    run's buy/sell claims are scored over the same forward window; holds
    assert no direction and contribute nothing.

    Returns:
        Brier / Brier-skill / reliability block; ``status="insufficient_history"``
        when no mature directional claim exists — never a fabricated number.
    """
    if horizon_bars <= 0:
        raise ValueError("horizon_bars must be positive")

    records, fetch_history = _resolve_inputs(records, limit, fetch_history)

    pairs: list[tuple[float, bool]] = []
    runs_evaluated = 0
    runs_pending = 0
    runs_skipped = 0
    skip_reasons = {
        "malformed_result": 0,
        "missing_or_conflicting_decisions": 0,
        "no_directional_action": 0,
        "unknown_action": 0,
        "missing_or_invalid_strength": 0,
        "invalid_composite_score": 0,
        "missing_record_date": 0,
        "missing_or_unusable_price_history": 0,
    }
    runs_duplicate = 0
    claim_counts = {
        "examined": 0,
        "evaluated": 0,
        "pending_maturity": 0,
        "no_directional_action": 0,
        "unknown_action": 0,
        "missing_or_invalid_strength": 0,
        "invalid_composite_score": 0,
        "missing_record_date": 0,
        "duplicate_record": 0,
        "duplicate_claim": 0,
        "missing_or_unusable_price_history": 0,
        "conflicting_decision": 0,
    }
    seen: set[str] = set()
    seen_claims: set[tuple[Any, ...]] = set()
    series_cache: dict[str, tuple[list[str], list[float]] | None] = {}

    async def _series(symbol: str) -> tuple[list[str], list[float]] | None:
        if symbol not in series_cache:
            try:
                data = await fetch_history(symbol)
            except Exception as e:  # noqa: BLE001 - one dead symbol must not sink the run
                logger.warning(f"[calibration] history fetch failed for {symbol}: {e}")
                data = None
            try:
                dates = list(data["dates"]) if data and data.get("dates") else []
                closes = [float(c) for c in data["close"]] if data and data.get("close") else []
                if (not dates or len(dates) != len(closes)
                        or any(not isinstance(d, str) for d in dates)
                        or any(a >= b for a, b in zip(dates, dates[1:], strict=False))):
                    series_cache[symbol] = None
                else:
                    series_cache[symbol] = dates, closes
            except (ValueError, TypeError, KeyError):
                series_cache[symbol] = None
        return series_cache[symbol]

    for record in records:
        try:
            result = json.loads(record.result) if record.result else None
        except (json.JSONDecodeError, TypeError):
            result = None
        if not isinstance(result, dict):
            runs_skipped += 1
            skip_reasons["malformed_result"] += 1
            continue

        claims = directional_claims(result)
        entries = dict(decision_entries(result))
        invalid_scores = {symbol for symbol, entry in entries.items() if invalid_composite_score(entry)}
        claims = {symbol: claim for symbol, claim in claims.items() if symbol not in invalid_scores}
        conflicts = conflicting_decision_symbols(result)
        claim_counts["examined"] += len(entries) + len(conflicts)
        claim_counts["conflicting_decision"] += len(conflicts)
        for symbol, entry in entries.items():
            kind = claim_action_kind(entry.get("action"))
            if symbol in invalid_scores:
                claim_counts["invalid_composite_score"] += 1
            elif kind == "neutral":
                claim_counts["no_directional_action"] += 1
            elif kind == "unknown":
                claim_counts["unknown_action"] += 1
            elif symbol not in claims:
                claim_counts["missing_or_invalid_strength"] += 1
        run_date = (record.created_at or "")[:10]
        if not claims:
            runs_skipped += 1
            if not entries:
                skip_reasons["missing_or_conflicting_decisions"] += 1
            elif invalid_scores:
                skip_reasons["invalid_composite_score"] += 1
            elif any(claim_direction(entry.get("action")) for entry in entries.values()):
                skip_reasons["missing_or_invalid_strength"] += 1
            elif any(claim_action_kind(entry.get("action")) == "unknown" for entry in entries.values()):
                skip_reasons["unknown_action"] += 1
            else:
                skip_reasons["no_directional_action"] += 1
            continue
        if not run_date:
            runs_skipped += 1
            skip_reasons["missing_record_date"] += 1
            claim_counts["missing_record_date"] += len(claims)
            continue

        # Same dedup key as the IC replay — a re-submitted request stores a
        # new record carrying the same date and claims; scoring both copies
        # double-counts one measurement in the Brier/reliability aggregates.
        fingerprint = _decisions_fingerprint(
            result, run_date, source=_decision_source(record, result)
        )
        if fingerprint is not None:
            if fingerprint in seen:
                runs_duplicate += 1
                claim_counts["duplicate_record"] += len(claims)
                continue
            seen.add(fingerprint)

        run_pairs: list[tuple[float, bool]] = []
        pending = False
        claims_processed = 0
        for symbol, (direction, confidence) in claims.items():
            if deduplicate_by_claim:
                claim_key = (
                    _decision_source(record, result),
                    decision_formula_version(result),
                    symbol,
                    run_date,
                    str(entries[symbol].get("action") or "").strip().lower(),
                    confidence,
                )
                if claim_key in seen_claims:
                    claim_counts["duplicate_claim"] += 1
                    continue
                seen_claims.add(claim_key)
            claims_processed += 1
            series = await _series(symbol)
            if series is None:
                claim_counts["missing_or_unusable_price_history"] += 1
                continue  # no data at all — the claim drops out
            dates, closes = series
            if run_date < dates[0]:
                # Record predates the fetched window — bar 0 would be a later
                # bar posing as the entry price. The claim drops out (not
                # pending: uncovered data is a skip, not immaturity).
                claim_counts["missing_or_unusable_price_history"] += 1
                continue
            entry_i = bisect_left(dates, run_date)
            if entry_i >= len(dates):
                pending = True
                claim_counts["pending_maturity"] += 1
                continue
            exit_i = entry_i + horizon_bars
            if exit_i >= len(closes):
                pending = True
                claim_counts["pending_maturity"] += 1
                continue
            entry, exit_price = closes[entry_i], closes[exit_i]
            if isfinite(entry) and isfinite(exit_price) and entry > 0 and exit_price > 0:
                run_pairs.append((confidence, claim_correct(direction, exit_price / entry - 1)))
                claim_counts["evaluated"] += 1
            else:
                claim_counts["missing_or_unusable_price_history"] += 1

        if not claims_processed:
            runs_duplicate += 1
            continue
        pairs.extend(run_pairs)
        if run_pairs:
            runs_evaluated += 1
        elif pending:
            runs_pending += 1
        else:
            runs_skipped += 1
            skip_reasons["missing_or_unusable_price_history"] += 1

    reconciliation, runs_reconciliation = _calibration_reconciliation(
        claim_counts, len(records), runs_evaluated, runs_pending, runs_skipped, runs_duplicate,
    )
    payload: dict[str, Any] = {
        "method": "brier_reliability",
        "horizon_bars": horizon_bars,
        "records_examined": len(records),
        "runs_evaluated": runs_evaluated,
        "runs_pending_maturity": runs_pending,
        "runs_skipped": runs_skipped,
        "runs_skipped_reasons": skip_reasons,
        "runs_duplicate": runs_duplicate,
        "claim_counts": claim_counts,
        "reconciliation": reconciliation,
        "runs_reconciliation": runs_reconciliation,
        "caveat": CALIBRATION_CAVEAT,
    }
    if not pairs:
        payload.update(predictions=0, status="insufficient_history")
        return payload

    outcomes = [1.0 if hit else 0.0 for _, hit in pairs]
    payload.update(
        predictions=len(pairs),
        base_rate=round(sum(outcomes) / len(outcomes), 4),
        avg_confidence=round(sum(p for p, _ in pairs) / len(pairs), 4),
        brier_score=brier_score(pairs),
        brier_skill_score=brier_skill_score(pairs),
        reliability=reliability_curve(pairs),
        status="ok",
    )
    return payload


async def evaluate_calibration_groups(
    *,
    horizon_bars: int = 20,
    limit: int = 200,
    records: list[AnalysisRecord] | None = None,
    fetch_history: HistoryFetcher | None = None,
) -> dict[str, Any]:
    """Report legacy calibration separately by execution path and formula version.

    Historical records without an explicit path remain unknown. Versions are
    never inferred from the current implementation.
    """
    if horizon_bars <= 0:
        raise ValueError("horizon_bars must be positive")
    records, fetch_history = _resolve_inputs(records, limit, fetch_history)
    grouped: dict[tuple[str, str | None], list[AnalysisRecord]] = {}
    for record in records:
        try:
            result = json.loads(record.result or "")
        except (ValueError, TypeError):
            result = {}
        if not isinstance(result, dict):
            result = {}
        source = _decision_source(record, result)
        version = decision_formula_version(result)
        grouped.setdefault((source, version), []).append(record)

    # A symbol may occur in several groups. Fetch its historical series once
    # for this report, including failures, rather than once per formula.
    history: dict[str, dict[str, Any] | None] = {}

    async def cached(symbol: str) -> dict[str, Any] | None:
        if symbol not in history:
            try:
                history[symbol] = await fetch_history(symbol)
            except Exception:
                history[symbol] = None
        return history[symbol]

    groups = []
    for (source, version), group_records in sorted(
        grouped.items(), key=lambda item: (item[0][0], item[0][1] or "")
    ):
        result = await evaluate_confidence_calibration(
            horizon_bars=horizon_bars, records=group_records, fetch_history=cached,
            deduplicate_by_claim=True,
        )
        groups.append({
            "source": source,
            "formula_version": version,
            "formula_version_known": version is not None,
            **result,
            "exclusion_notes": {
                "runs_skipped": (
                    "Malformed or conflicting decisions, invalid composite score, neutral or unknown action, "
                    "no directional claim with valid strength, missing record date, unavailable or invalid price history."
                ),
                "runs_pending_maturity": (
                    "No claim in the record could be evaluated yet and at least one "
                    "does not have the required forward observations."
                ),
                "runs_duplicate": (
                    "Every valid directional claim was already present on the same record date "
                    "within this source and formula group."
                ),
            },
        })
    return {
        "method": "legacy_calibration_by_source_and_formula",
        "horizon_bars": horizon_bars,
        "records_examined": len(records),
        "groups": groups,
        "caveat": (
            "These are legacy research diagnostics using the task creation date, not the "
            "first close after report visibility. Unknown versions are grouped as unknown, "
            "not assumed to share a formula. Do not treat the groups as calibrated win rates."
        ),
    }


async def evaluate_topk_portfolio(
    *,
    top_k: int = 1,
    horizon_bars: int = 20,
    limit: int = 200,
    records: list[AnalysisRecord] | None = None,
    fetch_history: HistoryFetcher | None = None,
) -> dict[str, Any]:
    """Money-terms sibling of the rank IC: hold the top-k scored names
    equal-weight; benchmark against the equal-weight whole cross-section.

    Same replay discipline as the IC view (per-horizon maturity, duplicate
    collapse, vintage-free display view) over the same forward returns; only
    the unit of analysis changes — from "did the ordering correlate" to "what
    did acting on the top of the ordering yield". A cross-section of n <= top_k
    symbols has no ranking edge to act on (the pick IS the market), so the run
    tallies ``runs_narrow`` instead of fabricating a zero excess.
    """
    if horizon_bars <= 0:
        raise ValueError("horizon_bars must be positive")
    if top_k <= 0:
        raise ValueError("top_k must be positive")

    records, fetch_history = _resolve_inputs(records, limit, fetch_history)
    bucket = (await _replay([horizon_bars], records, fetch_history))[horizon_bars]

    per_run: list[dict[str, Any]] = []
    excesses: list[float] = []
    runs_narrow = 0
    for run in bucket["evaluated"]:
        legs = run["legs"]
        if len(legs) <= top_k:
            runs_narrow += 1
            continue
        ranked = sorted(legs, key=lambda leg: leg["score"], reverse=True)
        top_return = fmean([leg["forward"] for leg in ranked[:top_k]])
        baseline_return = fmean([leg["forward"] for leg in ranked])
        excess = top_return - baseline_return
        excesses.append(excess)
        per_run.append(
            {
                "thread_id": run["thread_id"],
                "date": run["date"],
                "symbols": len(legs),
                "top_return": top_return,
                "baseline_return": baseline_return,
                "excess": excess,
                "regime_trend": run["regime_trend"],
            }
        )

    payload: dict[str, Any] = {
        "method": "topk_equal_weight_excess",
        "top_k": top_k,
        "horizon_bars": horizon_bars,
        "records_examined": len(records),
        "runs_evaluated": len(excesses),
        "runs_pending_maturity": bucket["pending"],
        "runs_skipped": bucket["skipped"],
        "runs_duplicate": bucket["duplicates"],
        "runs_narrow": runs_narrow,
        "per_run": per_run[-20:],
        "caveat": PORTFOLIO_CAVEAT,
    }
    if excesses:
        payload["excess_mean"] = fmean(excesses)
        payload["hit_rate"] = sum(1 for e in excesses if e > 0) / len(excesses)
    if len(excesses) >= 2:
        std = stdev(excesses)
        payload["excess_std"] = std
        if std > 0:
            payload["excess_t_stat"] = fmean(excesses) / std * sqrt(len(excesses))
        # Present-but-possibly-None (the ic_summary contract): the
        # overlap-corrected t is not estimable below 3 runs — refuse rather
        # than fall back to the i.i.d. figure the correction exists to fix.
        payload["excess_t_stat_nw"] = newey_west_t_stat(excesses, horizon_bars - 1)
    payload["status"] = "ok" if len(excesses) >= MIN_IC_RUNS else "insufficient_history"
    return payload


# ---------------------------------------------------------------------------
# IC-driven dimension weights: the feedback edge of the IC loop. The IC
# evidence computed above feeds back into the recommendation blend via
# adaptive_dimension_weights; this provider is the async, cached boundary
# the decision layer calls.
# ---------------------------------------------------------------------------

# Weights evidence updates at most every 30 minutes — the same freshness
# budget as the replay series cache, and cheap enough that every run of the
# decision pipeline can afford one consult.
WEIGHTS_EVIDENCE_TTL = 1800.0
_weights_cache: tuple[float, tuple[dict[str, float], dict[str, Any]]] | None = None


async def get_adaptive_dimension_weights(
    *,
    horizon_bars: int = 20,
    records: list[AnalysisRecord] | None = None,
    fetch_history: HistoryFetcher | None = None,
) -> tuple[dict[str, float], dict[str, Any]]:
    """Dimension weights blended toward measured IC, with provenance.

    The decision layer's consult point: static weights unless every
    directional dimension has a qualified IC summary (runs and dispersion
    gates live in ``adaptive_dimension_weights``). Never raises — a weights
    experiment must not take the decision pipeline down; any failure
    returns the static blend with the reason recorded.

    Cached 30 min on the production path only (no injected records/
    fetcher); injected calls recompute so tests stay isolated.
    """
    global _weights_cache
    from app.config import settings

    static = dict(STATIC_DIMENSION_WEIGHTS)
    default_path = records is None and fetch_history is None
    if default_path and not settings.ic_adaptive_weights_enabled:
        return static, {
            "mode": "static",
            "reason": "disabled (ic_adaptive_weights_enabled=false)",
            "static_weights": static,
            "weights": static,
            "lambda": None,
            "runs_weakest_dimension": None,
            "targets": None,
            "per_dimension": {},
        }

    now = monotonic()
    if (
        default_path
        and _weights_cache is not None
        and now - _weights_cache[0] < WEIGHTS_EVIDENCE_TTL
    ):
        return _weights_cache[1]

    try:
        payload = await evaluate_decision_ic(
            horizon_bars=horizon_bars,
            records=records,
            fetch_history=fetch_history,
            # Weights calibrate the live formula: same-vintage evidence only,
            # so stale-target runs cannot tilt today's blend (the display
            # endpoints keep the all-vintage view with the caveat).
            formula_version=DECISION_FORMULA_VERSION,
        )
        weights, provenance = adaptive_dimension_weights(payload.get("dimensions") or {})
        provenance["formula_version"] = DECISION_FORMULA_VERSION
        provenance["horizon_bars"] = horizon_bars
        provenance["runs_evaluated"] = payload.get("runs_evaluated")
    except Exception as exc:  # noqa: BLE001
        logger.warning(f"Adaptive weights fell back to static: {exc}")
        return static, {
            "mode": "static",
            "reason": f"evidence unavailable ({type(exc).__name__})",
            "static_weights": static,
            "weights": static,
            "lambda": None,
            "runs_weakest_dimension": None,
            "targets": None,
            "per_dimension": {},
        }

    result = (weights, provenance)
    if default_path:
        _weights_cache = (now, result)
    return result


def peek_dimension_weights() -> tuple[dict[str, float], dict[str, Any]] | None:
    """Synchronous snapshot of the cached weights, or ``None`` when cold.

    For callers that cannot await (the ReAct report path's validator): they
    read the snapshot the async decision path primed; a cold process uses
    the static blend — recorded in that run's own provenance.
    """
    if _weights_cache is None or monotonic() - _weights_cache[0] >= WEIGHTS_EVIDENCE_TTL:
        return None
    return _weights_cache[1]
