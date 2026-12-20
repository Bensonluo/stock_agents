#!/usr/bin/env python3
"""Write the walk-forward response used as page evidence, computed on a synthetic panel.

Run: .venv/bin/python scripts/acceptance/build_walkforward_sample.py [output.json]
The response is what ``run_walkforward_on_panel`` states for a panel in which one
symbol cannot fill at the first test open of fold 0, fundamentals disappear inside
the last test window, and the benchmark lacks the close before fold 0's first test
day. A browser then serves it in place of ``POST /api/quant/walkforward``. It is
synthetic evidence of what the page renders, not evidence about any security.
"""

from __future__ import annotations

import json
import sys
from dataclasses import replace
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

DEFAULT_OUTPUT = ROOT / "acceptance-evidence" / "phase-0" / "p0-b1-b2-b3" / "walkforward-response.json"


def build_response() -> dict:
    import numpy as np
    import pandas as pd

    from app.quant.service import run_walkforward_on_panel
    from app.quant.strategies.cross_sectional import CrossSectionalFactorStrategy
    from tests.unit.quant.conftest import synthetic_panel

    def factory():
        return CrossSectionalFactorStrategy(
            name="fundamental",
            factor_names=("quality_roe_ttm", "value_bp"),
            min_history=1,
            neutralize_sector=False,
            require_fundamental_coverage=True,
        )

    import app.quant.service as service

    original = service._candidate_factory
    service._candidate_factory = lambda name: factory if name == "fundamental" else original(name)
    try:
        panel = synthetic_panel(end="2026-01-30", n_bars=150)
        fundamentals = {
            key: pd.DataFrame(
                [[float(i + offset) for i in range(len(panel.symbols))]] * panel.n_bars,
                index=panel.dates,
                columns=panel.symbols,
            )
            for key, offset in (("roe_ttm", 1), ("book_equity", 10))
        }
        for values in fundamentals.values():
            values.iloc[112:] = float("nan")
        caps = pd.DataFrame(100.0, index=panel.dates, columns=panel.symbols)
        caps.iloc[112:] = float("nan")
        opens = panel.open.copy()
        opens.iloc[65, 0] = float("nan")
        benchmark = pd.Series(100.0 + np.arange(panel.n_bars), index=panel.dates, dtype=float)
        benchmark.iloc[64] = float("nan")
        panel = replace(
            panel,
            fundamentals=fundamentals,
            market_caps=caps,
            open=opens,
            benchmark_close=benchmark,
            benchmark_unaligned_close=benchmark,
        )
        result = run_walkforward_on_panel(
            panel,
            candidates=["fundamental"],
            train_bars=60,
            test_bars=20,
            purge_bars=5,
            embargo_bars=5,
            rebalance_freq="monthly",
            export_inputs=True,
            benchmark_meta="^SYNTH",
            membership_meta={"source": "synthetic"},
        )
    finally:
        service._candidate_factory = original
    # The loader's metadata as the page reads it; every value describes the synthetic panel.
    snapshot = result["input_snapshot"]
    data_meta = {
        "universe": "synthetic-8",
        "market": "us",
        "period": "1y",
        "bars": snapshot["bars"],
        "start": snapshot["start"],
        "end": snapshot["end"],
        "loaded_symbols": list(snapshot["symbols"]),
        "failed_symbols": [],
        "benchmark": "^SYNTH",
        "membership": None,
        "provider_backoff": None,
        "unpriced_tail_bars": None,
        "fundamentals": None,
    }
    return {"data_meta": data_meta, **result}


def main() -> int:
    output = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_OUTPUT
    output.parent.mkdir(parents=True, exist_ok=True)
    response = build_response()
    output.write_text(json.dumps(response, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({
        "output": str(output),
        "folds": [
            {k: fold.get(k) for k in ("fold", "status", "selected_candidate")} for fold in response["folds"]
        ],
        "oos_benchmark_status": response["oos_benchmark_status"],
        "reproducibility": response["input_snapshot"]["reproducibility"]["status"],
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
