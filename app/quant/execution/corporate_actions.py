"""Paper OMS corporate-action accounting (splits, bonus/transfer shares, cash dividends).

Market panels used for factor research and walk-forward backtests rely on split- and
dividend-adjusted series, while paper-trading execution and live mark-to-market use
current unadjusted prices. Applying corporate actions to the SQLite ledger on their
ex-dates bridges that gap: shares, average cost basis, pre-ex collar reference prices,
and cash stay continuous across splits and dividends without false drawdown spikes or
price-collar rejections.
"""

from __future__ import annotations

import math
import re
import sqlite3
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Literal

ActionType = Literal["split", "dividend"]

_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_SHARE_EPSILON = 1e-9
_MAX_DIVIDEND_TAX_RATE = 0.5
_DEFAULT_HISTORY_LIMIT = 100

CORPORATE_ACTIONS_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS quant_corporate_actions (
    action_id TEXT PRIMARY KEY,
    account_id TEXT NOT NULL,
    symbol TEXT NOT NULL,
    ex_date TEXT NOT NULL,
    action_type TEXT NOT NULL,
    value REAL NOT NULL,
    entitled_shares INTEGER NOT NULL,
    shares_before INTEGER NOT NULL,
    shares_after INTEGER NOT NULL,
    share_delta INTEGER NOT NULL,
    avg_cost_before REAL NOT NULL,
    avg_cost_after REAL NOT NULL,
    cash_delta REAL NOT NULL,
    source TEXT NOT NULL DEFAULT 'manual',
    description TEXT NOT NULL DEFAULT '',
    applied_at TEXT NOT NULL,
    UNIQUE (account_id, symbol, ex_date, action_type),
    FOREIGN KEY (account_id) REFERENCES quant_accounts(account_id)
);

CREATE INDEX IF NOT EXISTS idx_quant_corp_actions_acct_date
    ON quant_corporate_actions (account_id, ex_date DESC, applied_at DESC);
"""


def _validate_iso_date(value: str, field_name: str) -> str:
    text = str(value).strip()[:10]
    if not _ISO_DATE_RE.match(text):
        raise ValueError(f"{field_name} must be YYYY-MM-DD, got {value!r}")
    return text


@dataclass(frozen=True)
class CorporateActionEvent:
    """Canonical corporate action normalized to post-split ex-date units.

    Conventions:
      * ``action_type == "split"``: ``value`` is the share multiplier (e.g. ``10.0``
        for a 10-for-1 split, ``3.0`` for CN 10-bonus-8-transfer-12, ``0.2`` for a
        1-for-5 reverse split). Must be strictly positive and not equal to ``1.0``.
      * ``action_type == "dividend"``: ``value`` is cash per **post-split** share on
        ``ex_date`` (if a split shares the same ``ex_date``, the split applies first).
    """

    symbol: str
    ex_date: str
    action_type: ActionType
    value: float
    source: str = "manual"
    description: str = ""

    def __post_init__(self) -> None:
        sym = str(self.symbol).strip().upper()
        if not sym:
            raise ValueError("symbol must be non-empty")
        object.__setattr__(self, "symbol", sym)
        object.__setattr__(self, "ex_date", _validate_iso_date(self.ex_date, "ex_date"))

        if self.action_type not in ("split", "dividend"):
            raise ValueError(f"action_type must be 'split' or 'dividend', got {self.action_type!r}")

        val = float(self.value)
        if not math.isfinite(val) or val <= 0.0:
            raise ValueError(f"value must be a finite positive number, got {self.value!r}")
        if self.action_type == "split" and abs(val - 1.0) <= _SHARE_EPSILON:
            raise ValueError("split value must not equal 1.0")
        object.__setattr__(self, "value", val)
        object.__setattr__(self, "source", str(self.source or "manual").strip() or "manual")
        object.__setattr__(self, "description", str(self.description or "").strip())


@dataclass(frozen=True)
class AppliedCorporateAction:
    """Audit record persisted when a corporate action is applied to a paper account."""

    action_id: str
    account_id: str
    symbol: str
    ex_date: str
    action_type: ActionType
    value: float
    entitled_shares: int
    shares_before: int
    shares_after: int
    share_delta: int
    avg_cost_before: float
    avg_cost_after: float
    cash_delta: float
    source: str
    description: str
    applied_at: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "action_id": self.action_id,
            "account_id": self.account_id,
            "symbol": self.symbol,
            "ex_date": self.ex_date,
            "action_type": self.action_type,
            "value": self.value,
            "entitled_shares": self.entitled_shares,
            "shares_before": self.shares_before,
            "shares_after": self.shares_after,
            "share_delta": self.share_delta,
            "avg_cost_before": self.avg_cost_before,
            "avg_cost_after": self.avg_cost_after,
            "cash_delta": self.cash_delta,
            "source": self.source,
            "description": self.description,
            "applied_at": self.applied_at,
        }


def coalesce_corporate_actions(
    events: Sequence[CorporateActionEvent],
) -> list[CorporateActionEvent]:
    """Combine same-day duplicate-type events and order splits before dividends."""
    grouped: dict[tuple[str, str, ActionType], list[CorporateActionEvent]] = {}
    for event in events:
        key = (event.symbol, event.ex_date, event.action_type)
        grouped.setdefault(key, []).append(event)

    merged: list[CorporateActionEvent] = []
    for (symbol, ex_date, action_type), items in grouped.items():
        if action_type == "dividend":
            combined_value = sum(item.value for item in items)
        else:
            combined_value = 1.0
            for item in items:
                combined_value *= item.value
            if abs(combined_value - 1.0) <= _SHARE_EPSILON:
                continue

        descriptions = list(dict.fromkeys(i.description for i in items if i.description))
        merged.append(
            CorporateActionEvent(
                symbol=symbol,
                ex_date=ex_date,
                action_type=action_type,
                value=combined_value,
                source=items[0].source,
                description="; ".join(descriptions),
            )
        )

    merged.sort(key=lambda e: (e.ex_date, 0 if e.action_type == "split" else 1, e.symbol))
    return merged


def _compute_entitled_shares(
    conn: sqlite3.Connection,
    account_id: str,
    symbol: str,
    ex_date: str,
    action_type: ActionType,
) -> int:
    """Return record-date entitled shares from fills strictly before ``ex_date`` plus splits."""
    fill_row = conn.execute(
        """
        SELECT COALESCE(SUM(CASE WHEN side = 'buy' THEN shares ELSE -shares END), 0)
        FROM quant_fills
        WHERE account_id = ? AND symbol = ? AND substr(filled_at, 1, 10) < ?
        """,
        (account_id, symbol, ex_date),
    ).fetchone()
    net_fills = int(fill_row[0]) if fill_row else 0

    # Same-day split runs before same-day cash dividend, so dividends include ex_date <= ?.
    cmp_op = "<" if action_type == "split" else "<="
    split_row = conn.execute(
        f"""
        SELECT COALESCE(SUM(share_delta), 0)
        FROM quant_corporate_actions
        WHERE account_id = ? AND symbol = ? AND action_type = 'split' AND ex_date {cmp_op} ?
        """,
        (account_id, symbol, ex_date),
    ).fetchone()
    prior_split_delta = int(split_row[0]) if split_row else 0
    return max(0, net_fills + prior_split_delta)


def _split_cash_in_lieu_price(
    symbol: str,
    ratio: float,
    last_price: float,
    avg_cost: float,
    reference_prices: Mapping[str, float] | None,
) -> float:
    if reference_prices and symbol in reference_prices:
        ref = float(reference_prices[symbol])
        if math.isfinite(ref) and ref > 0.0:
            return ref
    base = last_price if last_price > 0.0 else avg_cost
    return (base / ratio) if base > 0.0 else 0.0


class CorporateActionStore:
    """SQLite mixin adding idempotent corporate-action accounting to ``QuantLedger``."""

    def earliest_open_position_date(self, account_id: str) -> str | None:
        """Earliest fill date among currently held symbols (bounds action lookups)."""
        with self._connect() as conn:  # type: ignore[attr-defined]
            row = conn.execute(
                """
                SELECT MIN(substr(f.filled_at, 1, 10))
                FROM quant_fills f
                INNER JOIN quant_positions p
                    ON p.account_id = f.account_id AND p.symbol = f.symbol
                WHERE p.account_id = ? AND p.shares > 0
                """,
                (account_id,),
            ).fetchone()
            if row and row[0]:
                return str(row[0])[:10]
            fallback = conn.execute(
                """
                SELECT MIN(substr(updated_at, 1, 10))
                FROM quant_positions
                WHERE account_id = ? AND shares > 0
                """,
                (account_id,),
            ).fetchone()
            return str(fallback[0])[:10] if fallback and fallback[0] else None

    def list_corporate_actions(
        self, account_id: str, *, limit: int = _DEFAULT_HISTORY_LIMIT
    ) -> list[dict[str, Any]]:
        """Return applied corporate-action audit rows for ``account_id``, newest first."""
        capped = max(1, min(int(limit), 5_000))
        with self._connect() as conn:  # type: ignore[attr-defined]
            rows = conn.execute(
                """
                SELECT * FROM quant_corporate_actions
                WHERE account_id = ?
                ORDER BY ex_date DESC, applied_at DESC, action_id DESC
                LIMIT ?
                """,
                (account_id, capped),
            ).fetchall()
        return [dict(r) for r in rows]

    def apply_corporate_actions(
        self,
        account_id: str,
        events: Sequence[CorporateActionEvent],
        *,
        as_of: str,
        reference_prices: Mapping[str, float] | None = None,
        dividend_tax_rate: float = 0.0,
    ) -> list[AppliedCorporateAction]:
        """Apply eligible corporate actions up to ``as_of`` atomically and idempotently."""
        as_of_date = _validate_iso_date(as_of, "as_of")
        tax_rate = float(dividend_tax_rate)
        if not (0.0 <= tax_rate <= _MAX_DIVIDEND_TAX_RATE):
            raise ValueError(
                f"dividend_tax_rate must be in [0.0, {_MAX_DIVIDEND_TAX_RATE}], got {tax_rate}"
            )

        ordered = [e for e in coalesce_corporate_actions(events) if e.ex_date <= as_of_date]
        if not ordered:
            return []

        now = datetime.now(UTC).isoformat()
        applied: list[AppliedCorporateAction] = []

        with self._connect() as conn:  # type: ignore[attr-defined]
            acct_row = conn.execute(
                "SELECT cash FROM quant_accounts WHERE account_id = ?",
                (account_id,),
            ).fetchone()
            if acct_row is None:
                raise KeyError(f"Unknown account_id: {account_id!r}")
            cash = float(acct_row["cash"])

            nav_row = conn.execute(
                "SELECT MAX(substr(as_of, 1, 10)) FROM quant_nav_history WHERE account_id = ?",
                (account_id,),
            ).fetchone()
            last_nav_date = str(nav_row[0])[:10] if nav_row and nav_row[0] else None

            for event in ordered:
                exists = conn.execute(
                    """
                    SELECT 1 FROM quant_corporate_actions
                    WHERE account_id = ? AND symbol = ? AND ex_date = ? AND action_type = ?
                    """,
                    (account_id, event.symbol, event.ex_date, event.action_type),
                ).fetchone()
                if exists is not None:
                    continue

                entitled = _compute_entitled_shares(
                    conn, account_id, event.symbol, event.ex_date, event.action_type
                )
                if entitled <= 0:
                    continue

                pos_row = conn.execute(
                    """
                    SELECT shares, avg_cost, bought_today, last_price
                    FROM quant_positions
                    WHERE account_id = ? AND symbol = ?
                    """,
                    (account_id, event.symbol),
                ).fetchone()

                should_adjust_last_price = last_nav_date is None or last_nav_date < event.ex_date

                if event.action_type == "split":
                    if pos_row is None or int(pos_row["shares"]) <= 0:
                        continue
                    record, cash_delta = self._apply_split_row(
                        conn,
                        account_id=account_id,
                        event=event,
                        entitled=entitled,
                        pos_row=pos_row,
                        should_adjust_last_price=should_adjust_last_price,
                        reference_prices=reference_prices,
                        now=now,
                    )
                else:
                    record, cash_delta = self._apply_dividend_row(
                        conn,
                        account_id=account_id,
                        event=event,
                        entitled=entitled,
                        pos_row=pos_row,
                        should_adjust_last_price=should_adjust_last_price,
                        tax_rate=tax_rate,
                        now=now,
                    )

                cash += cash_delta
                conn.execute(
                    "UPDATE quant_accounts SET cash = ?, updated_at = ? WHERE account_id = ?",
                    (cash, now, account_id),
                )
                conn.execute(
                    """
                    INSERT INTO quant_corporate_actions (
                        action_id, account_id, symbol, ex_date, action_type, value,
                        entitled_shares, shares_before, shares_after, share_delta,
                        avg_cost_before, avg_cost_after, cash_delta, source, description,
                        applied_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        record.action_id,
                        record.account_id,
                        record.symbol,
                        record.ex_date,
                        record.action_type,
                        record.value,
                        record.entitled_shares,
                        record.shares_before,
                        record.shares_after,
                        record.share_delta,
                        record.avg_cost_before,
                        record.avg_cost_after,
                        record.cash_delta,
                        record.source,
                        record.description,
                        record.applied_at,
                    ),
                )
                applied.append(record)

        return applied

    @staticmethod
    def _apply_split_row(
        conn: sqlite3.Connection,
        *,
        account_id: str,
        event: CorporateActionEvent,
        entitled: int,
        pos_row: sqlite3.Row,
        should_adjust_last_price: bool,
        reference_prices: Mapping[str, float] | None,
        now: str,
    ) -> tuple[AppliedCorporateAction, float]:
        shares_before = int(pos_row["shares"])
        avg_cost_before = float(pos_row["avg_cost"])
        bought_today = int(pos_row["bought_today"])
        last_price = float(pos_row["last_price"])
        ratio = event.value

        # Guard against IEEE-754 truncation (e.g. 30 * (10 / 3) == 99.99999999999999).
        exact_new = entitled * ratio
        whole_new = int(math.floor(exact_new + _SHARE_EPSILON))
        fractional = max(0.0, exact_new - whole_new)
        if fractional <= _SHARE_EPSILON:
            fractional = 0.0

        share_delta = whole_new - entitled
        shares_after = max(0, shares_before + share_delta)

        cil_price = _split_cash_in_lieu_price(
            event.symbol, ratio, last_price, avg_cost_before, reference_prices
        )
        cash_delta = fractional * cil_price

        if shares_after > 0:
            if entitled == shares_before:
                avg_cost_after = avg_cost_before / ratio
            else:
                retired_cost = (fractional / ratio) * avg_cost_before
                remaining_cost = max(0.0, shares_before * avg_cost_before - retired_cost)
                avg_cost_after = remaining_cost / shares_after
            new_last_price = (
                (last_price / ratio)
                if (should_adjust_last_price and last_price > 0.0)
                else last_price
            )
            conn.execute(
                """
                UPDATE quant_positions
                SET shares = ?, avg_cost = ?, bought_today = ?, last_price = ?, updated_at = ?
                WHERE account_id = ? AND symbol = ?
                """,
                (
                    shares_after,
                    avg_cost_after,
                    min(bought_today, shares_after),
                    new_last_price,
                    now,
                    account_id,
                    event.symbol,
                ),
            )
        else:
            avg_cost_after = 0.0
            conn.execute(
                "DELETE FROM quant_positions WHERE account_id = ? AND symbol = ?",
                (account_id, event.symbol),
            )

        record = AppliedCorporateAction(
            action_id=f"ca-{uuid.uuid4().hex[:12]}",
            account_id=account_id,
            symbol=event.symbol,
            ex_date=event.ex_date,
            action_type="split",
            value=ratio,
            entitled_shares=entitled,
            shares_before=shares_before,
            shares_after=shares_after,
            share_delta=shares_after - shares_before,
            avg_cost_before=avg_cost_before,
            avg_cost_after=avg_cost_after,
            cash_delta=cash_delta,
            source=event.source,
            description=event.description,
            applied_at=now,
        )
        return record, cash_delta

    @staticmethod
    def _apply_dividend_row(
        conn: sqlite3.Connection,
        *,
        account_id: str,
        event: CorporateActionEvent,
        entitled: int,
        pos_row: sqlite3.Row | None,
        should_adjust_last_price: bool,
        tax_rate: float,
        now: str,
    ) -> tuple[AppliedCorporateAction, float]:
        shares_before = int(pos_row["shares"]) if pos_row is not None else 0
        avg_cost = float(pos_row["avg_cost"]) if pos_row is not None else 0.0
        cash_delta = entitled * event.value * (1.0 - tax_rate)

        if pos_row is not None and should_adjust_last_price:
            last_price = float(pos_row["last_price"])
            if last_price > 0.0:
                adjusted_last = max(0.01, last_price - event.value)
                conn.execute(
                    """
                    UPDATE quant_positions
                    SET last_price = ?, updated_at = ?
                    WHERE account_id = ? AND symbol = ?
                    """,
                    (adjusted_last, now, account_id, event.symbol),
                )

        record = AppliedCorporateAction(
            action_id=f"ca-{uuid.uuid4().hex[:12]}",
            account_id=account_id,
            symbol=event.symbol,
            ex_date=event.ex_date,
            action_type="dividend",
            value=event.value,
            entitled_shares=entitled,
            shares_before=shares_before,
            shares_after=shares_before,
            share_delta=0,
            avg_cost_before=avg_cost,
            avg_cost_after=avg_cost,
            cash_delta=cash_delta,
            source=event.source,
            description=event.description,
            applied_at=now,
        )
        return record, cash_delta
