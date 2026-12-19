"""The audit of loaded bars: a close or a high or a low the board's daily price limit forbids.

An A-share closes at most one limit above or below its previous close, on an
adjusted series as on a raw one. A bar outside that band is therefore not a
move the market made: a bonus or a split the provider left unadjusted, two
adjustments joined in one series, or a bad print. The industry's rule of thumb
flags a one-day jump past about 20-25 % and confirms it against corporate
actions; the board's own limit is the tighter and exact bound for this market.
The audit states what it found and changes no bar: a name is never dropped or
repaired on the strength of a heuristic.
"""

from __future__ import annotations

import math

import pytest

from app.quant.data import loader as loader_mod
from app.quant.data.bar_audit import (
    LIMIT_TOLERANCE,
    MAX_NAMED_EXAMPLES,
    UNAUDITED_FIRST_BARS,
    audit_histories,
)
from app.quant.execution.cycle_data import cycle_data_meta


def _history(closes: list[float], *, open_=None, high=None, low=None) -> dict:
    n = len(closes)
    return {
        "dates": [f"2024-01-{day:02d}" for day in range(1, n + 1)],
        "open": open_ or list(closes),
        "high": high or list(closes),
        "low": low or list(closes),
        "close": list(closes),
        "volume": [100.0] * n,
    }


_FLAT = [10.0] * 8


class TestOneBar:
    def test_a_flat_history_is_clean(self) -> None:
        audit = audit_histories({"600000": _history(_FLAT)})
        assert audit is not None
        # Eight bars: the sixth is compared with the fifth, which is still unaudited.
        assert (audit["checked_bars"], audit["beyond_limit"], audit["symbols"]) == (2, 0, 0)
        assert audit["examples"] == []

    def test_an_unadjusted_bonus_is_found_with_its_move(self) -> None:
        closes = [*_FLAT[:6], 5.0, 5.0]

        audit = audit_histories({"600000": _history(closes)})

        assert audit is not None
        assert (audit["checked_bars"], audit["beyond_limit"], audit["symbols"]) == (2, 1, 1)
        [example] = audit["examples"]
        assert example == {
            "symbol": "600000",
            "date": "2024-01-07",
            "field": "close",
            "move_pct": -50.0,
            "limit_pct": 10.0,
        }

    @pytest.mark.parametrize(
        ("which", "value", "move"),
        [("open_", 11.5, 15.0), ("high", 12.0, 20.0), ("low", 8.5, -15.0)],
    )
    def test_every_price_of_the_bar_is_held_to_the_band(
        self, which: str, value: float, move: float
    ) -> None:
        """Only that price is outside the band: the bar's close stays inside it."""
        prices = [*_FLAT[:6], value]
        closes = [*_FLAT[:6], 10.0]

        audit = audit_histories({"600000": _history(closes, **{which: prices})})

        assert audit is not None
        [example] = audit["examples"]
        assert (example["field"], example["move_pct"]) == (which.rstrip("_"), move)

    def test_a_move_at_the_limit_is_clean(self) -> None:
        closes = [*_FLAT[:6], 11.0, 9.9]  # +10 % one day, -10 % the next

        audit = audit_histories({"600000": _history(closes)})

        assert audit is not None
        assert audit["beyond_limit"] == 0

    def test_rounding_of_an_adjusted_price_is_within_the_tolerance(self) -> None:
        # 4.00 to the limit is 4.40. A price scaled by an adjustment can print a
        # hair over it (4.41 is +10.25 %); that is not a fault of the series.
        closes = [4.00] * 6 + [4.41]

        audit = audit_histories({"600000": _history(closes)})

        assert audit is not None
        assert audit["beyond_limit"] == 0
        assert LIMIT_TOLERANCE >= 0.005

    @pytest.mark.parametrize(
        ("symbol", "limit"),
        [("300750", 20.0), ("688981", 20.0), ("830799", 30.0), ("000001", 10.0)],
    )
    def test_each_board_is_held_to_its_own_limit(self, symbol: str, limit: float) -> None:
        closes = [10.0] * 6 + [10.0 * (1 + limit / 100 + 0.05)]

        audit = audit_histories({symbol: _history(closes)})

        assert audit is not None
        assert [example["limit_pct"] for example in audit["examples"]] == [limit]

    def test_a_chinext_name_may_move_twenty_percent(self) -> None:
        closes = [10.0] * 6 + [12.0]

        audit = audit_histories({"300750": _history(closes)})

        assert audit is not None
        assert audit["beyond_limit"] == 0


class TestWhatIsAudited:
    def test_the_first_bars_of_a_history_are_left_alone(self) -> None:
        """A name's first days after listing have no limit; where the listing was
        is not known, so the first bars of every history go unaudited."""
        closes = [30.0, 44.0, 48.0, 40.0, 36.0, 33.0]

        audit = audit_histories({"600000": _history(closes)})

        assert audit is not None
        assert (audit["checked_bars"], audit["beyond_limit"]) == (0, 0)

    def test_a_bar_without_a_price_before_it_is_not_checked(self) -> None:
        closes = [*_FLAT[:6], float("nan"), 5.0, 5.0]

        audit = audit_histories({"600000": _history(closes)})

        assert audit is not None
        # The 5.0 after the missing close has a previous close only through the gap: not checked.
        assert (audit["checked_bars"], audit["beyond_limit"]) == (3, 1)

    def test_names_outside_the_a_share_boards_are_not_audited(self) -> None:
        audit = audit_histories({"AAPL": _history([10.0] * 6 + [1.0])})
        assert audit is None

    def test_nothing_loaded_states_nothing(self) -> None:
        assert audit_histories({}) is None

    def test_a_history_without_closes_is_skipped(self) -> None:
        audit = audit_histories({"600000": {"dates": [], "close": []}, "000001": _history(_FLAT)})
        assert audit is not None
        assert audit["symbols"] == 0


class TestTheReport:
    def test_the_examples_are_bounded_and_the_worst_first(self) -> None:
        histories = {
            f"60000{i}": _history([*_FLAT[:6], 5.0, 5.0]) for i in range(MAX_NAMED_EXAMPLES + 3)
        }
        histories["600009"] = _history([*_FLAT[:6], 30.0, 30.0])

        audit = audit_histories(histories)

        assert audit is not None
        assert audit["beyond_limit"] == MAX_NAMED_EXAMPLES + 4
        assert audit["symbols"] == MAX_NAMED_EXAMPLES + 4
        assert len(audit["examples"]) == MAX_NAMED_EXAMPLES
        assert audit["examples"][0]["symbol"] == "600009"  # +200 %, the largest move
        moves = [abs(example["move_pct"]) for example in audit["examples"]]
        assert moves == sorted(moves, reverse=True)

    def test_one_bar_counts_once_however_many_of_its_prices_are_outside(self) -> None:
        closes = [*_FLAT[:6], 20.0]
        audit = audit_histories({"600000": _history(closes, high=closes, low=[*_FLAT[:6], 4.0])})
        assert audit is not None
        assert (audit["beyond_limit"], len(audit["examples"])) == (1, 1)

    def test_the_report_states_its_rule(self) -> None:
        audit = audit_histories({"600000": _history(_FLAT)})
        assert audit is not None
        assert audit["unaudited_first_bars"] == UNAUDITED_FIRST_BARS
        assert "price limit" in audit["rule"]

    def test_every_move_is_a_finite_number(self) -> None:
        closes = [*_FLAT[:6], 0.0, 10.0]
        audit = audit_histories({"600000": _history(closes)})
        assert audit is not None
        assert all(math.isfinite(example["move_pct"]) for example in audit["examples"])


class TestWhereItIsServed:
    @pytest.mark.asyncio
    async def test_a_cn_load_states_the_audit(self) -> None:
        async def _history_fn(symbol: str, period: str) -> dict:
            return _history([10.0] * 6 + [5.0, 5.0]) if symbol == "600000" else _history(_FLAT)

        async def _no_benchmark(symbol: str) -> dict:
            raise AssertionError("the benchmark is not asked")

        _panel, meta = await loader_mod.load_market_panel(
            symbols=("600000", "000001"),
            market="cn",
            include_benchmark=False,
            use_market_store=False,
            min_bars=2,
            fetch_history_fn=_history_fn,
        )

        assert meta["bar_audit"]["beyond_limit"] == 1

    @pytest.mark.asyncio
    async def test_a_us_load_states_no_audit(self) -> None:
        async def _history_fn(symbol: str, period: str) -> dict:
            return _history([10.0] * 6 + [5.0, 5.0])

        _panel, meta = await loader_mod.load_market_panel(
            symbols=("AAPL",),
            market="us",
            include_benchmark=False,
            use_market_store=False,
            min_bars=2,
            fetch_history_fn=_history_fn,
        )

        assert "bar_audit" not in meta

    def test_the_cycle_keeps_the_audit_block(self) -> None:
        audit = {"checked_bars": 3, "beyond_limit": 0, "symbols": 0, "examples": []}
        meta = cycle_data_meta({"universe": "cn_preset", "bar_audit": audit})
        assert meta["bar_audit"] == audit

    def test_the_cycle_keeps_the_unpriced_tail_block(self) -> None:
        tail = {"names": 300, "bars": 300, "last": "2026-12-18"}
        meta = cycle_data_meta({"universe": "cn_preset", "unpriced_tail_bars": tail})

        assert meta["unpriced_tail_bars"] == tail
        assert "unpriced_tail_bars" not in cycle_data_meta({"universe": "cn_preset"})

    def test_the_cycle_states_no_audit_for_a_load_without_one(self) -> None:
        assert "bar_audit" not in cycle_data_meta({"universe": "cn_preset"})
