"""Regression tests for the daily cycle running several accounts against one ledger."""

from __future__ import annotations

from datetime import datetime

import pytest

from app.quant.execution.daily_cycle import run_paper_daily_cycle
from app.quant.execution.ledger import QuantLedger
from app.quant.execution.mandate import PaperMandate

# 2026-12-01 (Tue) follows 2026-11-30 (Mon, last November bar): a monthly execution day.
DUE_DAY = "2026-12-01"

_MANDATE = PaperMandate(
    universe="us_core_leaders",
    strategies=("cross_sectional", "defensive"),
    rebalance_freq="monthly",
)


def _loader(panel):
    """Fake universe loader that always serves ``panel``."""

    async def _load(**kwargs):
        return panel, {
            "universe": kwargs.get("universe"),
            "market": panel.market,
            "bars": panel.n_bars,
        }

    return _load


async def _no_marks(symbols, **kwargs):
    return {}


async def _no_actions(symbols, **kwargs):
    return {}


class TestAccountsSharingALedger:
    @pytest.mark.asyncio
    async def test_accounts_in_one_cycle_may_trade_the_same_symbol(self, tmp_path, make_panel):
        """Two accounts on the same mandate place orders with identical client order ids.

        With the id unique across the ledger, the second account failed on a constraint
        error and its rebalance was lost.
        """
        panel = make_panel(end=DUE_DAY)
        ledger = QuantLedger(db_path=tmp_path / "cycle.db")
        for account_id in ("desk-a", "desk-b"):
            ledger.create_account(account_id, f"Desk {account_id}", initial_cash=200_000.0)
            ledger.set_mandate(account_id, _MANDATE)

        result = await run_paper_daily_cycle(
            ledger=ledger,
            loader=_loader(panel),
            marks_fetcher=_no_marks,
            actions_fetcher=_no_actions,
            now=datetime(2026, 12, 1, 16, 0),
        )

        assert result["summary"]["failed"] == 0
        assert result["summary"]["rebalanced"] == 2
        ids_a = {fill["client_order_id"] for fill in ledger.list_fills("desk-a")}
        ids_b = {fill["client_order_id"] for fill in ledger.list_fills("desk-b")}
        # The same mandate on the same bars yields the same orders, ids included.
        assert ids_a
        assert ids_a == ids_b

        # A second cycle on the same day still trades nothing twice, in either account.
        again = await run_paper_daily_cycle(
            ledger=ledger,
            loader=_loader(panel),
            marks_fetcher=_no_marks,
            actions_fetcher=_no_actions,
            now=datetime(2026, 12, 1, 18, 0),
        )
        assert [report["fills"] for report in again["accounts"]] == [0, 0]
        assert len(ledger.list_fills("desk-b")) == len(ids_b)
