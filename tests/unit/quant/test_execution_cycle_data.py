"""What the paper-trading daily cycle keeps of its panel load's metadata.

The cycle used to discard what the panel loader returns next to the panel, so
its report said nothing about the data a day's marks and orders were built on,
while a manual rebalance carries that metadata under ``signal_meta``. The cycle
now keeps a compact form of it there: name lists become counts, a few examples
of what was not loaded stay, and the provider back-off's block is carried as it
is, under the key the back-off note already reads.
"""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import datetime
from typing import Any

import pytest

from app.quant.execution import daily_cycle
from app.quant.execution.cycle_data import cycle_data_meta, with_data_meta
from app.quant.execution.daily_cycle import run_paper_daily_cycle
from app.quant.execution.ledger import QuantLedger
from app.quant.execution.mandate import PaperMandate

# 2026-12-01 (Tue) follows 2026-11-30 (Mon, last November bar): a monthly execution day.
DUE_DAY = "2026-12-01"
# 2026-12-02 (Wed) follows 2026-12-01: no monthly execution.
QUIET_DAY = "2026-12-02"

_MANDATE = PaperMandate(
    universe="us_core_leaders",
    strategies=("cross_sectional", "defensive"),
    rebalance_freq="monthly",
)

_BACKOFF = {
    "yfinance-hist": {
        "state": "paused",
        "paused_until": "2026-12-02T09:05:00+00:00",
        "cooldown_seconds": 300.0,
        "consecutive_failures": 7,
        "escalations": 0,
        "skipped": 297,
    }
}
_MEMBERSHIP = {
    "universe": "cn_csi300_index",
    "index_code": "000300",
    "members": 307,
    "members_stale": False,
    "stale_reason": None,
    "cache_age_hours": 3.5,
    "caveat": "Latest published index membership, not point-in-time.",
}


def _load_meta(*, bars: int = 280, failed: int = 7, fundamentals: bool = True) -> dict[str, Any]:
    """Metadata in the shape ``load_market_panel`` returns for a wide universe."""
    loaded = [f"{600000 + number:06d}" for number in range(300)]
    reasons = {f"{688000 + number:06d}": f"why {number}" for number in range(failed)}
    meta: dict[str, Any] = {
        "universe": "cn_csi300_index",
        "market": "cn",
        "period": "2y",
        "bars": bars,
        "start": "2024-12-05",
        "end": "2026-12-04",
        "loaded_symbols": loaded,
        "failed_symbols": sorted(reasons),
        "failed_reasons": reasons,
        "benchmark": "000001.SS",
        "data_sha256": "a" * 64,
        "history_store": {"cached": 293, "fetched": 7, "stored": 5},
        "provider_backoff": _BACKOFF,
        "membership": _MEMBERSHIP,
    }
    if fundamentals:
        meta["fundamentals"] = {
            "enabled": True,
            "pit_lag_days": 1,
            "loaded_symbols": loaded[:280],
            "failed_symbols": loaded[280:] + sorted(reasons),
            "market_caps_symbols": loaded[:290],
            "fields": ["pe_ttm", "roe"],
            "restated_records_count": 4,
            "restatement_caveat": "Later filings may restate.",
        }
    return meta


class TestCycleDataMeta:
    def test_name_lists_become_counts_with_a_few_examples(self):
        block = cycle_data_meta(_load_meta())

        assert block["loaded_count"] == 300
        assert block["failed_count"] == 7
        # Five of the seven, by name; the wire value is pinned, not read off the module.
        assert block["failed_examples"] == [
            {"symbol": "688000", "reason": "why 0"},
            {"symbol": "688001", "reason": "why 1"},
            {"symbol": "688002", "reason": "why 2"},
            {"symbol": "688003", "reason": "why 3"},
            {"symbol": "688004", "reason": "why 4"},
        ]
        for gone in ("loaded_symbols", "failed_symbols", "failed_reasons", "history_store"):
            assert gone not in block

    def test_the_facts_that_need_no_list_are_copied(self):
        block = cycle_data_meta(_load_meta())

        assert {key: block[key] for key in ("universe", "market", "period")} == {
            "universe": "cn_csi300_index",
            "market": "cn",
            "period": "2y",
        }
        assert {key: block[key] for key in ("bars", "start", "end", "benchmark")} == {
            "bars": 280,
            "start": "2024-12-05",
            "end": "2026-12-04",
            "benchmark": "000001.SS",
        }
        assert block["data_sha256"] == "a" * 64

    def test_the_back_off_and_membership_blocks_are_carried_as_they_are(self):
        meta = _load_meta()

        block = cycle_data_meta(meta)

        assert block["provider_backoff"] == _BACKOFF
        assert block["membership"] == _MEMBERSHIP
        # A copy: the report never shares a row with the reading it was taken from.
        assert block["provider_backoff"] is not meta["provider_backoff"]
        assert block["membership"] is not meta["membership"]

    def test_nothing_is_carried_for_an_absent_or_empty_block(self):
        for value in (None, {}):
            meta = {**_load_meta(), "provider_backoff": value, "membership": value}

            block = cycle_data_meta(meta)

            assert "provider_backoff" not in block
            assert "membership" not in block

    def test_fundamentals_keep_their_counts_and_drop_their_name_lists(self):
        block = cycle_data_meta(_load_meta())["fundamentals"]

        assert block == {
            "pit_lag_days": 1,
            "loaded_count": 280,
            "failed_count": 27,
            "failed_examples": ["600280", "600281", "600282", "600283", "600284"],
            "market_caps_count": 290,
            "restated_records_count": 4,
            "restatement_caveat": "Later filings may restate.",
        }

    def test_fundamentals_are_not_carried_when_the_load_asked_for_none(self):
        assert "fundamentals" not in cycle_data_meta(_load_meta(fundamentals=False))

    def test_a_load_that_reports_less_states_only_what_it_reported(self):
        """A loader may return no name lists; no count is invented for them."""

        block = cycle_data_meta({"universe": "us_core_leaders", "market": "us", "bars": 280})

        assert block == {"universe": "us_core_leaders", "market": "us", "bars": 280}

    def test_names_without_reasons_are_counted_and_not_listed(self):
        meta = {**_load_meta(), "failed_reasons": None}

        block = cycle_data_meta(meta)

        assert block["failed_count"] == 7
        assert "failed_examples" not in block

    def test_examples_come_in_name_order_whatever_the_key_and_the_reason_are(self):
        meta = {**_load_meta(), "failed_reasons": {688001: 7, "688000": None, "687999": "x"}}

        assert cycle_data_meta(meta)["failed_examples"] == [
            {"symbol": "687999", "reason": "x"},
            {"symbol": "688000", "reason": "None"},
            {"symbol": "688001", "reason": "7"},
        ]

    def test_a_name_list_of_another_kind_is_not_counted(self):
        """The loader reports name lists as lists; anything else is not counted."""
        meta = {
            **_load_meta(),
            "loaded_symbols": "600000",
            "failed_symbols": None,
            "fundamentals": {"loaded_symbols": ("600000",), "failed_symbols": ("688000",)},
        }

        block = cycle_data_meta(meta)

        assert "loaded_count" not in block
        assert "failed_count" not in block
        assert "loaded_count" not in block["fundamentals"]
        assert "failed_count" not in block["fundamentals"]

    @pytest.mark.parametrize("meta", [None, [], "meta", 7])
    def test_metadata_of_another_kind_states_nothing(self, meta: Any):
        assert cycle_data_meta(meta) == {}

    def test_the_load_metadata_is_left_as_it_was(self):
        meta = _load_meta()
        before = json.dumps(meta, sort_keys=True)

        cycle_data_meta(meta)

        assert json.dumps(meta, sort_keys=True) == before

    def test_a_long_reason_is_cut_to_what_a_report_can_hold(self):
        meta = {**_load_meta(), "failed_reasons": {"688000": "x" * 400}}

        [entry] = cycle_data_meta(meta)["failed_examples"]

        assert entry["reason"] == "x" * 120
        assert entry["reason"] != "x" * 400

    def test_the_block_stays_small_whatever_the_universe(self):
        wide = {
            **_load_meta(),
            "loaded_symbols": [f"{number:06d}" for number in range(5_000)],
            "failed_symbols": [f"{900000 + number:06d}" for number in range(1_000)],
            "failed_reasons": {f"{900000 + number:06d}": "x" * 500 for number in range(1_000)},
        }
        assert len(json.dumps(wide)) > 500_000

        # A few hundred times smaller: what grows with the universe is gone.
        assert len(json.dumps(cycle_data_meta(wide))) < 2_000


class TestWithDataMeta:
    def test_the_block_sits_beside_the_signal_metadata(self):
        report = {
            "account_id": "a-1",
            "signal_meta": {"as_of_bar": "2026-11-30", "drawdown_scale": 1.0},
        }

        carried = with_data_meta(report, {"market": "us", "bars": 280})

        assert carried["signal_meta"] == {
            "as_of_bar": "2026-11-30",
            "drawdown_scale": 1.0,
            "data_meta": {"market": "us", "bars": 280},
        }
        assert report["signal_meta"] == {"as_of_bar": "2026-11-30", "drawdown_scale": 1.0}

    def test_a_report_with_no_signal_metadata_gets_the_block(self):
        carried = with_data_meta({"account_id": "a-1", "signal_meta": {}}, {"bars": 3})

        assert carried["signal_meta"] == {"data_meta": {"bars": 3}}

    def test_nothing_is_attached_when_there_is_nothing_to_state(self):
        report = {"account_id": "a-1", "signal_meta": {"as_of_bar": "2026-11-30"}}

        carried = with_data_meta(report, {})

        assert carried == report
        assert "data_meta" not in carried["signal_meta"]


def _account(ledger: QuantLedger, account_id: str, mandate: PaperMandate = _MANDATE) -> None:
    """Create an account whose mandate is already applied to its (empty) book."""
    ledger.create_account(account_id, f"Desk {account_id}", initial_cash=200_000.0)
    ledger.set_mandate(account_id, mandate)
    ledger.clear_pending_build(account_id, mandate)


def _loader(serves: dict[str, tuple[Any, Any]]):
    """A loader serving one ``(panel, metadata)`` pair per period."""

    async def _load(**kwargs):
        return serves[kwargs["period"]]

    return _load


async def _no_marks(symbols, **kwargs):
    return {}


async def _no_actions(symbols, **kwargs):
    return {}


async def _run(ledger: QuantLedger, loader, day: str):
    return await run_paper_daily_cycle(
        ledger=ledger,
        loader=loader,
        marks_fetcher=_no_marks,
        actions_fetcher=_no_actions,
        now=datetime.fromisoformat(f"{day}T16:00:00"),
    )


def _data_meta(report: dict[str, Any]) -> dict[str, Any]:
    return report["signal_meta"]["data_meta"]


class TestDailyCycleCarriesTheLoadMetadata:
    @pytest.mark.asyncio
    async def test_an_account_that_is_only_marked_states_its_data(self, tmp_path, make_panel):
        panel = make_panel(end=QUIET_DAY)
        meta = _load_meta(bars=panel.n_bars)
        ledger = QuantLedger(db_path=tmp_path / "cycle.db")
        _account(ledger, "a-1")

        result = await _run(ledger, _loader({"2y": (panel, meta)}), QUIET_DAY)

        [report] = result["accounts"]
        assert report["status"] == "marked"
        assert report["signal_meta"] == {"data_meta": cycle_data_meta(meta)}

    @pytest.mark.asyncio
    async def test_a_rebalanced_account_keeps_its_signal_metadata_and_gains_the_block(
        self, tmp_path, make_panel
    ):
        panel = make_panel(end=DUE_DAY)
        meta = _load_meta(bars=panel.n_bars)
        ledger = QuantLedger(db_path=tmp_path / "cycle.db")
        _account(ledger, "a-1")

        result = await _run(ledger, _loader({"2y": (panel, meta)}), DUE_DAY)

        [report] = result["accounts"]
        assert report["status"] == "rebalanced"
        assert report["signal_meta"]["as_of_bar"] == "2026-11-30"
        assert report["signal_meta"]["drawdown_scale"] == 1.0
        assert _data_meta(report) == cycle_data_meta(meta)

    @pytest.mark.asyncio
    async def test_each_load_reaches_its_own_accounts(self, tmp_path, make_panel):
        """Accounts that share a universe and a period share one load and its block."""
        panel = make_panel(end=QUIET_DAY)
        ledger = QuantLedger(db_path=tmp_path / "cycle.db")
        _account(ledger, "two-year")
        _account(ledger, "twin")
        _account(ledger, "one-year", replace(_MANDATE, period="1y"))
        two_year = _load_meta(bars=panel.n_bars)
        one_year = {**_load_meta(bars=240), "period": "1y"}

        result = await _run(
            ledger, _loader({"2y": (panel, two_year), "1y": (panel, one_year)}), QUIET_DAY
        )

        by_id = {report["account_id"]: report for report in result["accounts"]}
        assert by_id["two-year"]["signal_meta"]["data_meta"] == cycle_data_meta(two_year)
        assert (
            by_id["twin"]["signal_meta"]["data_meta"]
            == by_id["two-year"]["signal_meta"]["data_meta"]
        )
        assert _data_meta(by_id["one-year"]) == cycle_data_meta(one_year)

    @pytest.mark.asyncio
    async def test_an_account_that_fails_after_the_load_still_states_the_data(
        self, tmp_path, make_panel
    ):
        tiny = make_panel(end=QUIET_DAY, n_bars=1)
        meta = _load_meta(bars=1)
        ledger = QuantLedger(db_path=tmp_path / "cycle.db")
        _account(ledger, "a-1")

        result = await _run(ledger, _loader({"2y": (tiny, meta)}), QUIET_DAY)

        [report] = result["accounts"]
        assert (report["status"], report["reason"]) == ("failed", "insufficient_bars")
        assert _data_meta(report)["bars"] == 1

    @pytest.mark.asyncio
    async def test_a_failed_load_states_no_data(self, tmp_path):
        ledger = QuantLedger(db_path=tmp_path / "cycle.db")
        _account(ledger, "a-1")

        async def _no_panel(**kwargs):
            raise RuntimeError("no source answered")

        result = await _run(ledger, _no_panel, QUIET_DAY)

        [report] = result["accounts"]
        assert (report["status"], report["reason"]) == ("failed", "panel_load_failed")
        assert "data_meta" not in report["signal_meta"]

    @pytest.mark.asyncio
    async def test_accounts_the_cycle_skips_state_no_data(self, tmp_path, make_panel):
        panel = make_panel(end=QUIET_DAY)
        loader = _loader({"2y": (panel, _load_meta())})
        ledger = QuantLedger(db_path=tmp_path / "cycle.db")
        ledger.create_account("bare", "Desk bare", initial_cash=200_000.0)
        _account(ledger, "switched-off", replace(_MANDATE, enabled=False))

        switched_off = await _run(ledger, loader, QUIET_DAY)
        [bare] = (
            await run_paper_daily_cycle(
                ledger=ledger,
                loader=loader,
                marks_fetcher=_no_marks,
                actions_fetcher=_no_actions,
                account_id="bare",
                now=datetime.fromisoformat(f"{QUIET_DAY}T16:00:00"),
            )
        )["accounts"]

        assert [report["reason"] for report in switched_off["accounts"]] == ["mandate_disabled"]
        assert bare["reason"] == "no_mandate"
        for report in (*switched_off["accounts"], bare):
            assert "data_meta" not in report["signal_meta"]

    @pytest.mark.asyncio
    async def test_a_load_that_reports_nothing_attaches_nothing(self, tmp_path, make_panel):
        panel = make_panel(end=QUIET_DAY)
        ledger = QuantLedger(db_path=tmp_path / "cycle.db")
        _account(ledger, "a-1")

        result = await _run(ledger, _loader({"2y": (panel, None)}), QUIET_DAY)

        [report] = result["accounts"]
        assert report["status"] == "marked"
        assert "data_meta" not in report["signal_meta"]

    @pytest.mark.asyncio
    async def test_the_block_survives_the_audit_record(self, tmp_path, make_panel):
        panel = make_panel(end=QUIET_DAY)
        meta = _load_meta(bars=panel.n_bars)
        ledger = QuantLedger(db_path=tmp_path / "cycle.db")
        _account(ledger, "a-1")

        await _run(ledger, _loader({"2y": (panel, meta)}), QUIET_DAY)

        [record] = ledger.list_cycle_runs(limit=1)
        [stored] = record["result"]["accounts"]
        assert _data_meta(stored) == cycle_data_meta(meta)

    @pytest.mark.asyncio
    async def test_an_account_whose_run_raises_still_states_the_data(
        self, tmp_path, make_panel, monkeypatch
    ):
        panel = make_panel(end=QUIET_DAY)
        meta = _load_meta(bars=panel.n_bars)
        ledger = QuantLedger(db_path=tmp_path / "cycle.db")
        _account(ledger, "a-1")

        async def _raises(*args: Any, **kwargs: Any):
            raise RuntimeError("ledger locked")

        monkeypatch.setattr(daily_cycle, "_run_account", _raises)

        result = await _run(ledger, _loader({"2y": (panel, meta)}), QUIET_DAY)

        [report] = result["accounts"]
        assert (report["status"], report["reason"]) == ("failed", "unexpected_error")
        assert _data_meta(report) == cycle_data_meta(meta)
