"""Serve synthetic history records from an isolated temporary history database.

The records mix both save-path snapshots, the three legacy decision shapes, an
automatic-research run, an unknown and another formula version, a display
conflict and a byte-identical retry, so the statistics on the home page can be
read in a real browser. Every price is synthetic: the legacy calibration reads
a rising series and the strict replay a frozen contract-conformant snapshot.
Nothing is fetched and nothing is written outside the temporary directory.
"""

import argparse
import hashlib
import json
import os
import sys
import tempfile
from datetime import date, timedelta
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

OBSERVED = "2026-01-05T15:00:00+00:00"
STRICT_START, STRICT_END = date(2026, 1, 5), date(2026, 2, 10)


def _snapshot(
    source: str, version: str | None, symbol: str, action: dict[str, Any]
) -> dict[str, Any]:
    return {
        "decision_snapshot": {
            "source": source,
            "formula_version": version,
            "observed_at": OBSERVED,
            "decisions": {symbol: action},
        }
    }


def build_rows(version: str) -> list[tuple[str, dict[str, Any]]]:
    """Return (thread id, result payload) pairs in every stored decision shape."""
    buy = {"action": "buy", "confidence": 0.8}
    hold = {"action": "hold", "confidence": 0.6}
    by_symbol = {
        "report": {
            "sections": {
                "recommendations": {"by_symbol": {"H": {"action": "buy", "confidence": 0.7}}}
            }
        }
    }
    return [
        ("react-one", _snapshot("react", version, "A", buy)),
        ("react-retry", _snapshot("react", version, "A", buy)),
        ("pipeline-one", _snapshot("pipeline", version, "B", buy)),
        ("daily-20260105", _snapshot("pipeline", version, "C", buy)),
        ("legacy-decisions", {"decisions": {"E": buy}}),
        ("legacy-decision", {"decision": {"decisions": {"G": hold}}}),
        ("legacy-by-symbol", by_symbol),
        (
            "display-conflict",
            {
                "decisions": {"D": buy},
                "report": {
                    "sections": {
                        "recommendations": {
                            "by_symbol": {"D": {"action": "sell", "confidence": 0.8}}
                        }
                    }
                },
            },
        ),
        ("other-version", _snapshot("react", "decision-v0-test", "F", buy)),
        *_full_legacy_rows(),
    ]


def _full_legacy_rows() -> list[tuple[str, dict[str, Any]]]:
    """One pipeline report stored in each legacy decision shape.

    The report is the pipeline engine's own output for the neutral-hold sample;
    only the place its decisions live differs, so the report page can be read
    side by side for the three shapes a reader may still meet in history.
    """
    import copy

    from scripts.acceptance.serve_report_samples import build_samples

    payload = next(
        sample.payload
        for sample in build_samples()
        if sample.mode == "pipeline" and sample.state == "neutral_hold"
    )
    with_decision = copy.deepcopy(payload)
    top_level = copy.deepcopy(payload)
    top_level["decisions"] = top_level.pop("decision")["decisions"]
    by_symbol = copy.deepcopy(payload)
    by_symbol.pop("decision")
    return [
        ("legacy-full-decision", with_decision),
        ("legacy-full-top-decisions", top_level),
        ("legacy-full-by-symbol", by_symbol),
    ]


def seed(db: Any, version: str) -> list[dict[str, Any]]:
    """Write every row through the real storage path and return a manifest."""
    from app.storage.database import AnalysisRecord

    manifest = []
    for thread_id, payload in build_rows(version):
        symbols = payload.get("symbols") or ["A"]
        db.create_record(
            AnalysisRecord(thread_id=thread_id, symbols=json.dumps(symbols), query="合成样例")
        )
        db.update_status(thread_id, "completed", json.dumps(payload))
        manifest.append({"thread_id": thread_id, "shapes": sorted(payload)})
    return manifest


async def legacy_prices(symbol: str) -> dict[str, Any]:
    """A rising synthetic series after the observation date: a buy reads as correct."""
    start = date.today()
    return {
        "dates": [(start + timedelta(days=i)).isoformat() for i in range(25)],
        "close": [100 + i for i in range(25)],
    }


async def strict_series(symbol: str, **_kwargs: Any) -> dict[str, Any] | None:
    """A frozen snapshot that satisfies the replay contract, built for ``symbol``."""
    from app.tools.data.exchange_sessions import exchange_sessions
    from app.tools.data.replay_contract import build_replay_series

    schedule = exchange_sessions(STRICT_START, STRICT_END)
    rows = [
        {"date": session["date"], "close": 100.0, "adj_close": 99.0, "dividend": 0.0, "split": 0.0}
        for session in schedule["sessions"]
    ]
    for index, row in enumerate(rows):
        row["close"] += index
        row["adj_close"] = row["close"] * 0.99
    metadata = {
        "symbol": symbol,
        "exchangeName": "NYQ",
        "fullExchangeName": "NYSE",
        "exchangeTimezoneName": "America/New_York",
        "currency": "USD",
        "instrumentType": "EQUITY",
    }
    request = {
        "symbol": symbol,
        "start": STRICT_START.isoformat(),
        "end_inclusive": STRICT_END.isoformat(),
        "auto_adjust": False,
        "actions": True,
        "keepna": True,
    }
    fingerprint = {
        "symbol": symbol,
        "start": request["start"],
        "end": request["end_inclusive"],
        "metadata": metadata,
        "provider_version": "synthetic-1",
        "rows": rows,
    }
    snapshot = {
        "status": "observed",
        "provider": "synthetic",
        "provider_version": "synthetic-1",
        "requested_at": "2026-02-11T00:00:00+00:00",
        "exchange": "XNYS",
        "timezone": "America/New_York",
        "close_basis": "as_traded",
        "source_metadata": metadata,
        "rows": rows,
        "request": request,
        "snapshot_sha256": hashlib.sha256(
            json.dumps(fingerprint, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
        ).hexdigest(),
    }
    result = build_replay_series(snapshot, schedule, permitted_use=True)
    return result.series


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8766)
    args = parser.parse_args()
    os.environ.update(
        CHECKPOINT_BACKEND="memory",
        AKSHARE_ENABLED="false",
        YFINANCE_ENABLED="false",
        FINNHUB_ENABLED="false",
        DAILY_RUN_ENABLED="false",
        QUANT_PAPER_DAILY_ENABLED="false",
        DIRECTIONAL_REPLAY_V2_ENABLED="true",
        DIRECTIONAL_REPLAY_SOURCE_USE_CONFIRMED="true",
    )
    import uvicorn

    import app.api.routes.history as history
    import app.services.ic_service as ic_service
    import app.storage.database as storage

    with tempfile.TemporaryDirectory(prefix="stock-history-samples-") as directory:
        storage.DB_PATH = Path(directory) / "history.db"
        storage.Database._instance = None
        storage._db_instance = None
        db = storage.get_database()
        manifest = seed(db, ic_service.DECISION_FORMULA_VERSION)
        ic_service._cached_default_fetch = legacy_prices
        history.fetch_directional_history = strict_series
        print(
            json.dumps(
                {
                    "records": manifest,
                    "home_url": "/stock/",
                    "history_url": "/stock/history",
                    "prices": "synthetic",
                },
                ensure_ascii=False,
                indent=2,
            ),
            flush=True,
        )
        from app.main import app

        uvicorn.run(app, host="127.0.0.1", port=args.port)


if __name__ == "__main__":
    main()
