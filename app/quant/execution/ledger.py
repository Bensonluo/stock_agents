"""SQLite portfolio ledger and PaperOMS orchestrating idempotent low-frequency trading."""

from __future__ import annotations

import json
import sqlite3
import threading
from collections.abc import Mapping
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pandas as pd

from app.backtest.costs import CN_STOCK, US_STOCK
from app.quant.data.panel import MarketKind
from app.quant.execution.broker import BrokerAdapter, PaperBroker
from app.quant.execution.corporate_actions import (
    CORPORATE_ACTIONS_SCHEMA_SQL,
    AppliedCorporateAction,
    CorporateActionEvent,
    CorporateActionStore,
)
from app.quant.execution.cycle_store import CYCLE_RUNS_SCHEMA_SQL, CycleRunStore
from app.quant.execution.ledger_migrations import (
    FILLS_SCHEMA_SQL,
    ORDERS_SCHEMA_SQL,
    migrate_account_scoped_orders,
    migrate_cycle_traces,
)
from app.quant.execution.mandate_store import (
    MANDATE_SCHEMA_SQL,
    MandateStore,
    migrate_mandate_schema,
)
from app.quant.execution.models import (
    BlockedOrder,
    FillRecord,
    NavSnapshot,
    OrderRequest,
    PortfolioAccount,
    Position,
    RiskCheckResult,
)
from app.quant.execution.rebalancer import RebalanceConfig, plan_rebalance
from app.quant.execution.risk_gate import PreTradeRiskGate
from app.quant.portfolio.capital_fit import CapitalFit, capital_fit_block
from app.quant.portfolio.lot_fit import LotFit, lot_fit_block

DEFAULT_QUANT_DB_PATH = Path(__file__).resolve().parents[3] / "data" / "quant_oms.db"

# How many of the orders a rebalance laid aside under the minimum trade amount its
# report lists. A wide book can lay aside hundreds; the total is always stated.
MAX_LISTED_BLOCKED_ORDERS = 20

# The account book: accounts, their positions, and NAV history. Orders and fills are
# defined next to the migration that rebuilds them, in ``ledger_migrations``.
_ACCOUNTS_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS quant_accounts (
    account_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    market TEXT NOT NULL DEFAULT 'us',
    initial_cash REAL NOT NULL,
    cash REAL NOT NULL,
    peak_equity REAL NOT NULL,
    kill_switch_active INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS quant_positions (
    account_id TEXT NOT NULL,
    symbol TEXT NOT NULL,
    shares INTEGER NOT NULL,
    avg_cost REAL NOT NULL,
    bought_today INTEGER NOT NULL DEFAULT 0,
    last_price REAL NOT NULL DEFAULT 0.0,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (account_id, symbol),
    FOREIGN KEY (account_id) REFERENCES quant_accounts(account_id)
);

CREATE TABLE IF NOT EXISTS quant_nav_history (
    account_id TEXT NOT NULL,
    as_of TEXT NOT NULL,
    equity REAL NOT NULL,
    cash REAL NOT NULL,
    market_value REAL NOT NULL,
    drawdown REAL NOT NULL,
    daily_return REAL,
    positions_count INTEGER NOT NULL,
    turnover REAL NOT NULL DEFAULT 0.0,
    PRIMARY KEY (account_id, as_of),
    FOREIGN KEY (account_id) REFERENCES quant_accounts(account_id)
);
"""


@dataclass(frozen=True)
class RebalanceExecutionReport:
    """Complete audit report of a single OMS rebalance run.

    ``lot_fit`` is the reading of what whole lots keep out of the book, taken
    before trading at ``pre_equity`` under lots of ``lot_size`` shares. It is
    ``None`` when nothing was measured. ``capital_fit`` is the fit of the target
    to ``pre_equity`` the desk's rules asked for; ``None`` when they asked for
    none, or when there was nothing to fit.

    ``blocked_orders`` are the orders the planner laid aside under
    ``min_trade_notional``. They are not in ``planned_orders`` and never reached
    the risk gate or the broker.
    """

    rebalance_id: str
    account_id: str
    as_of: str
    planned_orders: list[OrderRequest]
    approved_orders: list[OrderRequest]
    rejected: list[RiskCheckResult]
    fills: list[FillRecord]
    nav_snapshot: NavSnapshot
    lot_fit: LotFit | None
    lot_size: int
    pre_equity: float
    capital_fit: CapitalFit | None = None
    blocked_orders: list[BlockedOrder] = field(default_factory=list)
    min_trade_notional: float = 0.0

    def lot_fit_reading(self) -> dict[str, float | int] | None:
        """``lot_fit`` as the block that goes on the wire, or ``None``."""
        if self.lot_fit is None:
            return None
        return lot_fit_block(self.lot_fit, equity=self.pre_equity, lot_size=self.lot_size)

    def blocked_orders_reading(self) -> dict[str, Any] | None:
        """The orders the minimum trade amount held back, or ``None`` when it held none.

        ``orders`` lists the largest ``MAX_LISTED_BLOCKED_ORDERS`` by notional,
        then by symbol; ``total`` and ``notional`` count every order held back.
        """
        if not self.blocked_orders:
            return None
        ranked = sorted(self.blocked_orders, key=lambda row: (-row.notional, row.symbol))
        return {
            "min_trade_notional": self.min_trade_notional,
            "total": len(self.blocked_orders),
            "notional": round(sum(row.notional for row in self.blocked_orders), 4),
            "orders": [
                {
                    "symbol": row.symbol,
                    "side": row.side,
                    "shares": row.shares,
                    "notional": row.notional,
                    "reason": row.reason,
                }
                for row in ranked[:MAX_LISTED_BLOCKED_ORDERS]
            ],
        }

    def capital_fit_reading(self) -> dict[str, float | int] | None:
        """``capital_fit`` as the block that goes on the wire, or ``None``."""
        if self.capital_fit is None:
            return None
        return capital_fit_block(self.capital_fit, equity=self.pre_equity, lot_size=self.lot_size)


class QuantLedger(MandateStore, CorporateActionStore, CycleRunStore):
    """Thread-safe SQLite store for paper/live quant accounts, orders, fills, and NAV."""

    def __init__(self, db_path: Path | str | None = None) -> None:
        self.db_path = Path(db_path) if db_path is not None else DEFAULT_QUANT_DB_PATH
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._init_schema()

    @contextmanager
    def _connect(self):
        with self._lock:
            conn = sqlite3.connect(str(self.db_path), timeout=30.0)
            conn.row_factory = sqlite3.Row
            try:
                yield conn
                conn.commit()
            except Exception:
                conn.rollback()
                raise
            finally:
                conn.close()

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                _ACCOUNTS_SCHEMA_SQL
                + ORDERS_SCHEMA_SQL
                + FILLS_SCHEMA_SQL
                + MANDATE_SCHEMA_SQL
                + CORPORATE_ACTIONS_SCHEMA_SQL
                + CYCLE_RUNS_SCHEMA_SQL
            )
            migrate_mandate_schema(conn)
            migrate_account_scoped_orders(conn)

    def create_account(
        self,
        account_id: str,
        name: str,
        *,
        initial_cash: float = 1_000_000.0,
        market: MarketKind = "us",
    ) -> PortfolioAccount:
        if initial_cash <= 0:
            raise ValueError(f"initial_cash must be positive, got {initial_cash}")
        now = datetime.now(UTC).isoformat()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO quant_accounts (
                    account_id, name, market, initial_cash, cash, peak_equity,
                    kill_switch_active, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, 0, ?, ?)
                """,
                (account_id, name, market, initial_cash, initial_cash, initial_cash, now, now),
            )
        return PortfolioAccount(
            account_id=account_id,
            name=name,
            market=market,
            initial_cash=initial_cash,
            cash=initial_cash,
            peak_equity=initial_cash,
            kill_switch_active=False,
            positions={},
        )

    def get_account(self, account_id: str) -> PortfolioAccount | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM quant_accounts WHERE account_id = ?", (account_id,)
            ).fetchone()
            if row is None:
                return None
            pos_rows = conn.execute(
                "SELECT * FROM quant_positions WHERE account_id = ? AND shares > 0 ORDER BY symbol",
                (account_id,),
            ).fetchall()

        positions = {
            str(p["symbol"]): Position(
                symbol=str(p["symbol"]),
                shares=int(p["shares"]),
                avg_cost=float(p["avg_cost"]),
                bought_today=int(p["bought_today"]),
                last_price=float(p["last_price"]),
            )
            for p in pos_rows
        }
        return PortfolioAccount(
            account_id=str(row["account_id"]),
            name=str(row["name"]),
            market=row["market"],
            initial_cash=float(row["initial_cash"]),
            cash=float(row["cash"]),
            peak_equity=float(row["peak_equity"]),
            kill_switch_active=bool(row["kill_switch_active"]),
            positions=positions,
        )

    def list_accounts(self) -> list[PortfolioAccount]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT account_id FROM quant_accounts ORDER BY created_at DESC"
            ).fetchall()
        accounts: list[PortfolioAccount] = []
        for r in rows:
            acct = self.get_account(str(r["account_id"]))
            if acct is not None:
                accounts.append(acct)
        return accounts

    def set_kill_switch(self, account_id: str, *, active: bool) -> PortfolioAccount:
        now = datetime.now(UTC).isoformat()
        with self._connect() as conn:
            cur = conn.execute(
                "UPDATE quant_accounts SET kill_switch_active = ?, updated_at = ? WHERE account_id = ?",
                (1 if active else 0, now, account_id),
            )
            if cur.rowcount == 0:
                raise KeyError(f"Unknown account_id: {account_id!r}")
        acct = self.get_account(account_id)
        assert acct is not None
        return acct

    def list_client_order_ids(self, account_id: str) -> frozenset[str]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT client_order_id FROM quant_orders WHERE account_id = ?",
                (account_id,),
            ).fetchall()
        return frozenset(str(r["client_order_id"]) for r in rows)

    def record_rejected_order(self, check: RiskCheckResult) -> None:
        o = check.order
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR IGNORE INTO quant_orders (
                    client_order_id, rebalance_id, account_id, symbol, side, shares,
                    reference_price, status, reject_reasons, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, 'rejected', ?, ?)
                """,
                (
                    o.client_order_id,
                    o.rebalance_id,
                    o.account_id,
                    o.symbol,
                    o.side,
                    o.shares,
                    o.reference_price,
                    json.dumps(list(check.violations)),
                    o.created_at or datetime.now(UTC).isoformat(),
                ),
            )

    def apply_fill(
        self, order: OrderRequest, fill: FillRecord, *, trace_payload: dict[str, Any] | None = None
    ) -> PortfolioAccount:
        """Atomically record order + fill and update cash and position ledger."""
        now = fill.filled_at or datetime.now(UTC).isoformat()
        with self._connect() as conn:
            acct_row = conn.execute(
                "SELECT cash, peak_equity FROM quant_accounts WHERE account_id = ?",
                (order.account_id,),
            ).fetchone()
            if acct_row is None:
                raise KeyError(f"Unknown account_id: {order.account_id!r}")

            cash = float(acct_row["cash"])
            pos_row = conn.execute(
                "SELECT shares, avg_cost, bought_today FROM quant_positions WHERE account_id = ? AND symbol = ?",
                (order.account_id, order.symbol),
            ).fetchone()
            cur_shares = int(pos_row["shares"]) if pos_row else 0
            cur_avg = float(pos_row["avg_cost"]) if pos_row else 0.0
            cur_bought = int(pos_row["bought_today"]) if pos_row else 0

            if fill.side == "buy":
                outlay = fill.gross_value + fill.commission_and_tax
                new_cash = cash - outlay
                new_shares = cur_shares + fill.shares
                new_avg = (cur_shares * cur_avg + outlay) / new_shares if new_shares > 0 else 0.0
                new_bought = cur_bought + fill.shares
            else:
                proceeds = fill.gross_value - fill.commission_and_tax
                new_cash = cash + proceeds
                new_shares = max(0, cur_shares - fill.shares)
                new_avg = cur_avg if new_shares > 0 else 0.0
                new_bought = min(cur_bought, new_shares)

            conn.execute(
                """
                INSERT INTO quant_orders (
                    client_order_id, rebalance_id, account_id, symbol, side, shares,
                    reference_price, status, reject_reasons, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, 'filled', '[]', ?)
                """,
                (
                    order.client_order_id,
                    order.rebalance_id,
                    order.account_id,
                    order.symbol,
                    order.side,
                    fill.shares,
                    order.reference_price,
                    order.created_at or now,
                ),
            )
            conn.execute(
                """
                INSERT INTO quant_fills (
                    fill_id, client_order_id, rebalance_id, account_id, symbol, side,
                    shares, fill_price, gross_value, commission_and_tax, slippage_cost,
                    impact_cost, realized_pnl, filled_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    fill.fill_id,
                    fill.client_order_id,
                    fill.rebalance_id,
                    fill.account_id,
                    fill.symbol,
                    fill.side,
                    fill.shares,
                    fill.fill_price,
                    fill.gross_value,
                    fill.commission_and_tax,
                    fill.slippage_cost,
                    fill.impact_cost,
                    fill.realized_pnl,
                    now,
                ),
            )
            if new_shares > 0:
                conn.execute(
                    """
                    INSERT INTO quant_positions (
                        account_id, symbol, shares, avg_cost, bought_today, last_price, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(account_id, symbol) DO UPDATE SET
                        shares = excluded.shares,
                        avg_cost = excluded.avg_cost,
                        bought_today = excluded.bought_today,
                        last_price = excluded.last_price,
                        updated_at = excluded.updated_at
                    """,
                    (
                        order.account_id,
                        order.symbol,
                        new_shares,
                        new_avg,
                        new_bought,
                        fill.fill_price,
                        now,
                    ),
                )
            else:
                conn.execute(
                    "DELETE FROM quant_positions WHERE account_id = ? AND symbol = ?",
                    (order.account_id, order.symbol),
                )

            conn.execute(
                "UPDATE quant_accounts SET cash = ?, updated_at = ? WHERE account_id = ?",
                (new_cash, now, order.account_id),
            )
            if trace_payload is not None:
                # The trace tables are additive: created by the first run that
                # traces, never by opening a ledger that only holds orders.
                migrate_cycle_traces(conn)
                kind = trace_payload["kind"]
                cycle_date = trace_payload["cycle_date"]
                prior = conn.execute(
                    "SELECT payload_json, rerun_count FROM paper_cycle_traces "
                    "WHERE account_id=? AND cycle_date=? AND kind=?",
                    (order.account_id, cycle_date, kind),
                ).fetchone()
                previous = json.loads(prior["payload_json"]) if prior else {}
                evidence = list(previous.get("fills") or [])
                evidence.append(asdict(fill))
                count = prior["rerun_count"] if prior else 0
                partial = {
                    **previous, **trace_payload, "fills": evidence, "status": "incomplete",
                    "pending_review": True, "review_reason": "trace_incomplete",
                    "_in_progress": True, "rerun_count": count,
                    "close_marks": previous.get("close_marks", []),
                    "manual_interventions": previous.get("manual_interventions", []),
                }
                conn.execute(
                    "INSERT OR REPLACE INTO paper_cycle_traces VALUES (?,?,?,?,?)",
                    (order.account_id, cycle_date, kind, json.dumps(partial, allow_nan=False), count),
                )

        acct = self.get_account(order.account_id)
        assert acct is not None
        return acct

    def record_nav(
        self,
        account_id: str,
        prices: Mapping[str, float],
        *,
        as_of: str,
        turnover: float | None = None,
        reset_t_plus_1: bool = False,
    ) -> NavSnapshot:
        """Write (or upsert) the NAV snapshot for trading date ``as_of``.

        ``turnover=None`` keeps whatever turnover is already stored for ``as_of``,
        so re-marking a date never erases the record of that day's rebalance.
        """
        now = datetime.now(UTC).isoformat()
        with self._connect() as conn:
            acct_row = conn.execute(
                "SELECT cash, peak_equity FROM quant_accounts WHERE account_id = ?",
                (account_id,),
            ).fetchone()
            if acct_row is None:
                raise KeyError(f"Unknown account_id: {account_id!r}")

            if turnover is None:
                prior = conn.execute(
                    "SELECT turnover FROM quant_nav_history WHERE account_id = ? AND as_of = ?",
                    (account_id, as_of),
                ).fetchone()
                turnover = float(prior["turnover"]) if prior is not None else 0.0

            pos_rows = conn.execute(
                "SELECT symbol, shares, avg_cost, last_price FROM quant_positions WHERE account_id = ?",
                (account_id,),
            ).fetchall()

            # CN T+1 is a trading-date rule: only locks from buys made *before* ``as_of``
            # are released, so a same-day mark after a rebalance never frees same-day buys.
            if reset_t_plus_1:
                self._release_prior_day_locks(conn, account_id, as_of, now)

            market_val = 0.0
            for p in pos_rows:
                sym = str(p["symbol"])
                sh = int(p["shares"])
                fallback = (
                    float(p["last_price"]) if float(p["last_price"]) > 0 else float(p["avg_cost"])
                )
                px = float(prices.get(sym, fallback))
                market_val += sh * px
                conn.execute(
                    "UPDATE quant_positions SET last_price = ?, updated_at = ? "
                    "WHERE account_id = ? AND symbol = ?",
                    (px, now, account_id, sym),
                )

            cash = float(acct_row["cash"])
            equity = cash + market_val
            peak = max(float(acct_row["peak_equity"]), equity)
            drawdown = max(0.0, (peak - equity) / peak) if peak > 0 else 0.0

            prev_row = conn.execute(
                "SELECT equity FROM quant_nav_history WHERE account_id = ? AND as_of < ? "
                "ORDER BY as_of DESC LIMIT 1",
                (account_id, as_of),
            ).fetchone()
            daily_ret: float | None = None
            if prev_row is not None and float(prev_row["equity"]) > 0:
                daily_ret = round(equity / float(prev_row["equity"]) - 1.0, 6)

            conn.execute(
                "UPDATE quant_accounts SET peak_equity = ?, updated_at = ? WHERE account_id = ?",
                (peak, now, account_id),
            )
            conn.execute(
                """
                INSERT INTO quant_nav_history (
                    account_id, as_of, equity, cash, market_value, drawdown,
                    daily_return, positions_count, turnover
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(account_id, as_of) DO UPDATE SET
                    equity = excluded.equity,
                    cash = excluded.cash,
                    market_value = excluded.market_value,
                    drawdown = excluded.drawdown,
                    daily_return = excluded.daily_return,
                    positions_count = excluded.positions_count,
                    turnover = excluded.turnover
                """,
                (
                    account_id,
                    as_of,
                    round(equity, 4),
                    round(cash, 4),
                    round(market_val, 4),
                    round(drawdown, 6),
                    daily_ret,
                    len(pos_rows),
                    round(turnover, 6),
                ),
            )

        return NavSnapshot(
            account_id=account_id,
            as_of=as_of,
            equity=round(equity, 4),
            cash=round(cash, 4),
            market_value=round(market_val, 4),
            drawdown=round(drawdown, 6),
            daily_return=daily_ret,
            positions_count=len(pos_rows),
            turnover=round(turnover, 6),
        )

    @staticmethod
    def _release_prior_day_locks(
        conn: sqlite3.Connection, account_id: str, as_of: str, now: str
    ) -> int:
        """Clear ``bought_today`` for positions whose latest buy predates ``as_of``.

        Returns the number of positions released. ``filled_at`` is the trading date for
        paper fills and an ISO timestamp otherwise, so comparing the first ten
        characters handles both forms.
        """
        locked = conn.execute(
            "SELECT symbol FROM quant_positions WHERE account_id = ? AND bought_today > 0",
            (account_id,),
        ).fetchall()
        released = 0
        for row in locked:
            sym = str(row["symbol"])
            last_buy = conn.execute(
                "SELECT MAX(filled_at) FROM quant_fills "
                "WHERE account_id = ? AND symbol = ? AND side = 'buy'",
                (account_id, sym),
            ).fetchone()
            last_buy_date = str(last_buy[0])[:10] if last_buy is not None and last_buy[0] else ""
            if last_buy_date < as_of:
                conn.execute(
                    "UPDATE quant_positions SET bought_today = 0, updated_at = ? "
                    "WHERE account_id = ? AND symbol = ?",
                    (now, account_id, sym),
                )
                released += 1
        return released

    def roll_t_plus_1(self, account_id: str, as_of: str) -> int:
        """Release CN T+1 sell locks for shares bought on trading days before ``as_of``."""
        now = datetime.now(UTC).isoformat()
        with self._connect() as conn:
            return self._release_prior_day_locks(conn, account_id, as_of, now)

    def has_rebalance(self, account_id: str, rebalance_id: str) -> bool:
        """True when any order (filled or rejected) was already recorded for this rebalance id."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT 1 FROM quant_orders WHERE account_id = ? AND rebalance_id = ? LIMIT 1",
                (account_id, rebalance_id),
            ).fetchone()
        return row is not None

    def get_nav_row(self, account_id: str, as_of: str) -> dict[str, Any] | None:
        """Return the stored NAV snapshot for one trading date, if any."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM quant_nav_history WHERE account_id = ? AND as_of = ?",
                (account_id, as_of),
            ).fetchone()
        return dict(row) if row is not None else None

    def list_orders(self, account_id: str, *, limit: int = 200) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM quant_orders WHERE account_id = ? ORDER BY created_at DESC LIMIT ?",
                (account_id, limit),
            ).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["reject_reasons"] = json.loads(d["reject_reasons"])
            out.append(d)
        return out

    def list_fills(self, account_id: str, *, limit: int = 200) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM quant_fills WHERE account_id = ? ORDER BY filled_at DESC LIMIT ?",
                (account_id, limit),
            ).fetchall()
        return [dict(r) for r in rows]

    def list_nav_history(self, account_id: str) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM quant_nav_history WHERE account_id = ? ORDER BY as_of ASC",
                (account_id,),
            ).fetchall()
        return [dict(r) for r in rows]


class PaperOMS:
    """End-to-end low-frequency OMS connecting rebalancer, risk gate, broker, and ledger."""

    def __init__(
        self,
        *,
        ledger: QuantLedger,
        broker: BrokerAdapter | None = None,
        risk_gate: PreTradeRiskGate | None = None,
        rebalance_config: RebalanceConfig | None = None,
    ) -> None:
        self.ledger = ledger
        self.broker = broker
        self.risk_gate = risk_gate or PreTradeRiskGate()
        self.rebalance_config = rebalance_config

    @property
    def _rules(self) -> RebalanceConfig:
        """The rules the desk plans under: the ones it was built with, or the defaults."""
        return self.rebalance_config or RebalanceConfig()

    def set_kill_switch(self, account_id: str, *, active: bool) -> PortfolioAccount:
        return self.ledger.set_kill_switch(account_id, active=active)

    def apply_corporate_actions(
        self,
        account_id: str,
        events: list[CorporateActionEvent] | tuple[CorporateActionEvent, ...],
        *,
        as_of: str,
        reference_prices: Mapping[str, float] | None = None,
        dividend_tax_rate: float = 0.0,
    ) -> list[AppliedCorporateAction]:
        return self.ledger.apply_corporate_actions(
            account_id,
            events,
            as_of=as_of,
            reference_prices=reference_prices,
            dividend_tax_rate=dividend_tax_rate,
        )

    def mark_to_market(
        self,
        account_id: str,
        prices: Mapping[str, float],
        *,
        as_of: str,
        reset_t_plus_1: bool = True,
    ) -> NavSnapshot:
        return self.ledger.record_nav(
            account_id, prices, as_of=as_of, reset_t_plus_1=reset_t_plus_1
        )

    def rebalance_to_weights(
        self,
        account_id: str,
        target_weights: pd.Series | Mapping[str, float],
        prices: Mapping[str, float],
        *,
        rebalance_id: str,
        as_of: str,
        sectors: Mapping[str, str] | None = None,
        adv_notional: Mapping[str, float] | None = None,
        daily_vols: Mapping[str, float] | None = None,
        trace_payload: dict[str, Any] | None = None,
    ) -> RebalanceExecutionReport:
        account = self.ledger.get_account(account_id)
        if account is None:
            raise KeyError(f"Unknown account_id: {account_id!r}")

        # A new trading day releases CN T+1 locks from earlier days, so the first ledger
        # action of the day may be the rebalance itself.
        if self.ledger.roll_t_plus_1(account_id, as_of) > 0:
            account = self.ledger.get_account(account_id)
            if account is None:
                raise KeyError(f"Unknown account_id: {account_id!r}")

        pre_equity = account.equity_at_prices(prices)
        rules = self._rules
        plan = plan_rebalance(
            account,
            target_weights,
            prices,
            rebalance_id=rebalance_id,
            config=rules,
            as_of=as_of,
        )
        planned = plan.orders
        if trace_payload is not None:
            trace_payload = {
                **trace_payload,
                "target": {str(k): str(v) for k, v in target_weights.items()},
                "constrained_target": {k: str(v) for k, v in (plan.constrained_target or {}).items()},
                "intended_orders": [asdict(order) for order in planned],
                "rejects": [asdict(order) for order in plan.blocked_orders],
            }

        existing_ids = self.ledger.list_client_order_ids(account_id)
        approved, results = self.risk_gate.evaluate_slate(
            account,
            planned,
            prices=prices,
            sectors=sectors,
            adv_notional=adv_notional,
            existing_client_order_ids=existing_ids,
        )
        rejected = [r for r in results if not r.approved]
        if trace_payload is not None:
            trace_payload["rejects"].extend(
                {"order": asdict(item.order), "reasons": list(item.violations)}
                for item in rejected
            )
        for rej in rejected:
            if rej.order.client_order_id not in existing_ids:
                self.ledger.record_rejected_order(rej)

        broker = self.broker or PaperBroker(
            cost_model=CN_STOCK if account.market == "cn" else US_STOCK
        )

        fills: list[FillRecord] = []
        traded_notional = 0.0
        live_acct = account

        for order in approved:
            px = float(prices.get(order.symbol, order.reference_price))
            pos = live_acct.positions.get(order.symbol)
            avg_cost = pos.avg_cost if pos is not None else 0.0

            fill = broker.submit_order(
                order,
                market_price=px,
                avg_cost=avg_cost,
                adv_notional=adv_notional.get(order.symbol) if adv_notional else None,
                daily_vol=daily_vols.get(order.symbol) if daily_vols else None,
                filled_at=as_of,
            )

            # Final cash affordability guard for buys
            if (
                fill.side == "buy"
                and (fill.gross_value + fill.commission_and_tax) > live_acct.cash + 1e-6
            ):
                rej = RiskCheckResult(
                    approved=False,
                    violations=("insufficient_cash_post_costs",),
                    order=order,
                )
                rejected.append(rej)
                self.ledger.record_rejected_order(rej)
                continue

            if trace_payload is None:
                live_acct = self.ledger.apply_fill(order, fill)
            else:
                live_acct = self.ledger.apply_fill(order, fill, trace_payload=trace_payload)
            fills.append(fill)
            traded_notional += fill.gross_value

        turnover = (0.5 * traded_notional / pre_equity) if pre_equity > 0 else 0.0
        nav = self.ledger.record_nav(
            account_id, prices, as_of=as_of, turnover=turnover, reset_t_plus_1=False
        )
        return RebalanceExecutionReport(
            rebalance_id=rebalance_id,
            account_id=account_id,
            as_of=as_of,
            planned_orders=planned,
            approved_orders=approved,
            rejected=rejected,
            fills=fills,
            nav_snapshot=nav,
            lot_fit=plan.lot_fit,
            lot_size=plan.lot_size,
            pre_equity=pre_equity,
            capital_fit=plan.capital_fit,
            blocked_orders=plan.blocked_orders,
            min_trade_notional=rules.min_trade_notional,
        )
