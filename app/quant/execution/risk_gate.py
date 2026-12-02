"""Pre-trade risk controls inspired by SEC Rule 15c3-5 and institutional OMS practice.

Evaluates every order in a rebalance slate against cumulative shadow state:
idempotency deduplication, restricted list, operator/drawdown kill switch
(blocking buys while permitting risk-reducing sells), CN T+1 sell lock, price
collar fat-finger check, single-order notional limit, ADV participation cap,
post-trade single-name and sector concentration caps, and cumulative turnover.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from app.quant.execution.models import OrderRequest, PortfolioAccount, RiskCheckResult


@dataclass(frozen=True)
class PreTradeRiskLimits:
    """Configurable hard limits enforced prior to broker order submission."""

    max_single_order_pct: float = 0.25
    max_single_weight: float = 0.25
    max_sector_weight: float | None = 0.40
    max_rebalance_turnover: float = 0.80
    max_adv_participation: float | None = 0.10
    max_drawdown_kill_switch: float = 0.20
    restricted_symbols: frozenset[str] = frozenset()
    enforce_t_plus_1: bool | None = None
    price_collar_pct: float = 0.12

    def __post_init__(self) -> None:
        if self.max_single_order_pct <= 0 or self.max_single_weight <= 0:
            raise ValueError("Position and order percentage limits must be positive")
        if self.max_rebalance_turnover <= 0:
            raise ValueError("max_rebalance_turnover must be positive")
        if self.max_drawdown_kill_switch <= 0:
            raise ValueError("max_drawdown_kill_switch must be positive")


class PreTradeRiskGate:
    """Stateless-per-call pre-trade risk validator with cumulative basket tracking."""

    def __init__(self, limits: PreTradeRiskLimits | None = None) -> None:
        self.limits = limits or PreTradeRiskLimits()

    def evaluate_slate(
        self,
        account: PortfolioAccount,
        orders: Sequence[OrderRequest],
        *,
        prices: Mapping[str, float],
        sectors: Mapping[str, str] | None = None,
        adv_notional: Mapping[str, float] | None = None,
        existing_client_order_ids: frozenset[str] = frozenset(),
    ) -> tuple[list[OrderRequest], list[RiskCheckResult]]:
        """Evaluate every order sequentially and return ``(approved, all_results)``."""
        lim = self.limits
        equity = account.equity_at_prices(prices)
        enforce_t1 = (
            lim.enforce_t_plus_1 if lim.enforce_t_plus_1 is not None else (account.market == "cn")
        )

        # Mutable shadow state updated ONLY when an order is approved
        shadow_shares: dict[str, int] = {sym: pos.shares for sym, pos in account.positions.items()}
        shadow_bought_today: dict[str, int] = {
            sym: pos.bought_today for sym, pos in account.positions.items()
        }
        seen_ids: set[str] = set(existing_client_order_ids)
        cumulative_notional = 0.0

        peak = max(account.peak_equity, equity)
        current_dd = max(0.0, (peak - equity) / peak) if peak > 0 else 0.0

        approved: list[OrderRequest] = []
        results: list[RiskCheckResult] = []

        for order in orders:
            violations: list[str] = []
            sym = order.symbol
            px = float(prices.get(sym, order.reference_price))
            notional = order.shares * px

            # 1. Duplicate client_order_id deduplication
            if order.client_order_id in seen_ids:
                violations.append(f"duplicate_client_order_id:{order.client_order_id}")

            # 2. Basic sanity & restricted list
            if order.shares <= 0 or px <= 0.0:
                violations.append("invalid_quantity_or_price")
            if sym in lim.restricted_symbols:
                violations.append(f"restricted_symbol:{sym}")

            # 3. Kill switch & drawdown circuit breaker (blocks BUYs; allows risk-reducing SELLs)
            if order.side == "buy":
                if account.kill_switch_active:
                    violations.append("kill_switch_active")
                if current_dd >= lim.max_drawdown_kill_switch - 1e-12:
                    violations.append(
                        f"drawdown_kill_switch:{current_dd:.4f}>={lim.max_drawdown_kill_switch:.4f}"
                    )

            # 4. CN T+1 sell lock & short-sell prevention
            if order.side == "sell":
                held = shadow_shares.get(sym, 0)
                if order.shares > held:
                    violations.append(f"insufficient_shares:{order.shares}>{held}")
                if enforce_t1:
                    sellable = max(0, held - shadow_bought_today.get(sym, 0))
                    if order.shares > sellable:
                        violations.append(f"t_plus_1_lock:{order.shares}>{sellable}")

            # 5. Fat-finger price collar against last known mark
            pos = account.positions.get(sym)
            if pos is not None and pos.last_price > 0.0 and lim.price_collar_pct > 0.0:
                dev = abs(px / pos.last_price - 1.0)
                if dev > lim.price_collar_pct + 1e-12:
                    violations.append(f"price_collar_breach:{dev:.4f}>{lim.price_collar_pct:.4f}")

            # 6. Single-order fat-finger notional cap (applies to risk-increasing buys;
            # never traps the account from liquidating an existing holding)
            if (
                order.side == "buy"
                and equity > 0.0
                and (notional / equity) > lim.max_single_order_pct + 1e-9
            ):
                violations.append(
                    f"max_single_order_pct:{notional / equity:.4f}>{lim.max_single_order_pct:.4f}"
                )

            # 7. ADV participation check
            if (
                lim.max_adv_participation is not None
                and adv_notional is not None
                and sym in adv_notional
                and float(adv_notional[sym]) > 0.0
            ):
                part = notional / float(adv_notional[sym])
                if part > lim.max_adv_participation + 1e-9:
                    violations.append(
                        f"adv_participation_exceeded:{part:.4f}>{lim.max_adv_participation:.4f}"
                    )

            # 8 & 9. Post-trade single-name and sector concentration caps (for buys)
            if order.side == "buy" and equity > 0.0:
                post_shares = shadow_shares.get(sym, 0) + order.shares
                post_weight = (post_shares * px) / equity
                if post_weight > lim.max_single_weight + 1e-9:
                    violations.append(
                        f"max_single_weight:{post_weight:.4f}>{lim.max_single_weight:.4f}"
                    )

                if sectors and lim.max_sector_weight is not None and sym in sectors:
                    sec = sectors[sym]
                    sec_val = 0.0
                    for s_sym, s_sec in sectors.items():
                        if s_sec != sec:
                            continue
                        sh = post_shares if s_sym == sym else shadow_shares.get(s_sym, 0)
                        s_px = float(
                            prices.get(
                                s_sym,
                                (
                                    account.positions[s_sym].last_price
                                    if s_sym in account.positions
                                    else 0.0
                                ),
                            )
                        )
                        sec_val += sh * max(s_px, 0.0)
                    sec_w = sec_val / equity
                    if sec_w > lim.max_sector_weight + 1e-9:
                        violations.append(
                            f"max_sector_weight:{sec}={sec_w:.4f}>{lim.max_sector_weight:.4f}"
                        )

            # 10. Cumulative one-way basket turnover cap
            if equity > 0.0:
                next_to = 0.5 * (cumulative_notional + notional) / equity
                if next_to > lim.max_rebalance_turnover + 1e-9:
                    violations.append(
                        f"max_rebalance_turnover:{next_to:.4f}>{lim.max_rebalance_turnover:.4f}"
                    )

            ok = len(violations) == 0
            results.append(RiskCheckResult(approved=ok, violations=tuple(violations), order=order))
            if ok:
                approved.append(order)
                seen_ids.add(order.client_order_id)
                cumulative_notional += notional
                if order.side == "buy":
                    shadow_shares[sym] = shadow_shares.get(sym, 0) + order.shares
                    shadow_bought_today[sym] = shadow_bought_today.get(sym, 0) + order.shares
                else:
                    shadow_shares[sym] = shadow_shares.get(sym, 0) - order.shares

        return approved, results
