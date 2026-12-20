"""Multi-asset market data panel with microstructure masks and PIT slicing.

A multi-strategy, multi-factor low-frequency quant system operates on aligned
cross-sectional panels (``dates x symbols``) rather than isolated single-stock
frames.  ``MarketPanel`` enforces:

- Strictly monotonic, deduplicated, timezone-naive trading dates across every
  OHLCV field and optional auxiliary matrices (traded amount, market caps,
  benchmark close, sector mapping).
- Zero-lookahead forward returns (``next_open`` mode enters at bar ``t+1`` open
  and exits at bar ``t+1+horizon`` open).
- Market microstructure masks (tradability, CN A-share board-specific price
  limits for locked limit-up / limit-down bars).
- Strict point-in-time truncation (``slice_until``) and deterministic hashing
  for experiment reproducibility manifests.
"""

from __future__ import annotations

import hashlib
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, Literal

import numpy as np
import pandas as pd

MarketKind = Literal["us", "cn", "hk", "mixed"]
RebalanceFreq = Literal["daily", "weekly", "biweekly", "monthly"] | int

_REQUIRED_OHLCV = ("open", "high", "low", "close", "volume")
_CN_EXCHANGE_SUFFIXES = (".SS", ".SZ", ".SH", ".BJ")


def cn_price_limit_pct(symbol: str) -> float | None:
    """Return the daily price-limit fraction for a CN A-share symbol, or None.

    Board rules (standard non-ST shares):
    - ChiNext (300/301) and STAR (688/689): +/-20%
    - Beijing Stock Exchange (8xx/4xx/920): +/-30%
    - Main board (60x/00x): +/-10%
    Non-CN symbols (US, HK, indices) return ``None``.
    """
    code = symbol.strip().upper()
    for suffix in _CN_EXCHANGE_SUFFIXES:
        if code.endswith(suffix):
            code = code[: -len(suffix)]
            break
    if not (len(code) == 6 and code.isdigit()):
        return None
    if code.startswith(("300", "301", "688", "689")):
        return 0.20
    if code.startswith(("8", "4", "920")):
        return 0.30
    if code.startswith(("60", "00")):
        return 0.10
    return None


def _normalize_timestamp(value: str | pd.Timestamp) -> pd.Timestamp:
    ts = pd.Timestamp(value)
    if ts.tzinfo is not None:
        ts = ts.tz_localize(None)
    return ts


def _normalize_index(index: pd.Index) -> pd.DatetimeIndex:
    dt_index = pd.to_datetime(index)
    if dt_index.tz is not None:
        dt_index = dt_index.tz_localize(None)
    return dt_index


def _extract_symbol_frame(raw: pd.DataFrame, symbol: str) -> pd.DataFrame:
    if raw.empty:
        raise ValueError(f"Empty price DataFrame for symbol {symbol!r}")
    col_map = {str(col).strip().lower(): col for col in raw.columns}
    missing = [name for name in _REQUIRED_OHLCV if name not in col_map]
    if missing:
        raise ValueError(f"Symbol {symbol!r} missing required OHLCV columns: {missing}")

    frame = pd.DataFrame(
        {name: pd.to_numeric(raw[col_map[name]], errors="coerce") for name in _REQUIRED_OHLCV},
        index=_normalize_index(raw.index),
    )
    if "amount" in col_map:
        frame["amount"] = pd.to_numeric(raw[col_map["amount"]], errors="coerce")

    if not frame.index.is_monotonic_increasing:
        frame = frame.sort_index()
    if frame.index.has_duplicates:
        frame = frame[~frame.index.duplicated(keep="last")]
    return frame.astype(float)


def _align_series(
    series: pd.Series | pd.DataFrame | None, dates: pd.DatetimeIndex
) -> pd.Series | None:
    if series is None:
        return None
    if isinstance(series, pd.DataFrame):
        col_map = {str(c).strip().lower(): c for c in series.columns}
        if "close" not in col_map:
            raise ValueError("Benchmark DataFrame must contain a 'Close' column")
        extracted = pd.to_numeric(series[col_map["close"]], errors="coerce")
    else:
        extracted = pd.to_numeric(series, errors="coerce")

    out = pd.Series(extracted.to_numpy(dtype=float), index=_normalize_index(extracted.index))
    if not out.index.is_monotonic_increasing:
        out = out.sort_index()
    if out.index.has_duplicates:
        out = out[~out.index.duplicated(keep="last")]
    return out.reindex(dates)


@dataclass(frozen=True)
class MarketPanel:
    """Immutable aligned multi-asset OHLCV panel (``dates x symbols``)."""

    open: pd.DataFrame
    high: pd.DataFrame
    low: pd.DataFrame
    close: pd.DataFrame
    volume: pd.DataFrame
    amount: pd.DataFrame | None = None
    market_caps: pd.DataFrame | None = None
    fundamentals: dict[str, pd.DataFrame] = field(default_factory=dict)
    benchmark_close: pd.Series | None = None
    sectors: dict[str, str] = field(default_factory=dict)
    market: MarketKind = "us"
    benchmark_unaligned_close: pd.Series | None = None

    def __post_init__(self) -> None:
        if self.close.empty:
            raise ValueError("MarketPanel requires at least one bar and one symbol")
        dates = self.close.index
        cols = self.close.columns
        if not isinstance(dates, pd.DatetimeIndex):
            raise ValueError("MarketPanel index must be a DatetimeIndex")
        if not dates.is_monotonic_increasing or dates.has_duplicates:
            raise ValueError("MarketPanel dates must be strictly increasing and unique")

        for name in _REQUIRED_OHLCV:
            df = getattr(self, name)
            if not df.index.equals(dates) or not df.columns.equals(cols):
                raise ValueError(f"Panel field {name!r} is not aligned to close index/columns")

        for opt_name in ("amount", "market_caps"):
            opt_df = getattr(self, opt_name)
            if opt_df is not None and (
                not opt_df.index.equals(dates) or not opt_df.columns.equals(cols)
            ):
                raise ValueError(f"Panel field {opt_name!r} is not aligned to close index/columns")

        for fund_name, fund_df in self.fundamentals.items():
            if not fund_df.index.equals(dates) or not fund_df.columns.equals(cols):
                raise ValueError(
                    f"Fundamental field {fund_name!r} is not aligned to close index/columns"
                )

        if self.benchmark_close is not None and not self.benchmark_close.index.equals(dates):
            raise ValueError("benchmark_close must be aligned to panel dates")

    @property
    def dates(self) -> pd.DatetimeIndex:
        return self.close.index

    @property
    def symbols(self) -> tuple[str, ...]:
        return tuple(str(col) for col in self.close.columns)

    @property
    def n_bars(self) -> int:
        return int(len(self.close.index))

    @property
    def n_symbols(self) -> int:
        return int(len(self.close.columns))

    @classmethod
    def from_symbol_frames(
        cls,
        frames: Mapping[str, pd.DataFrame],
        *,
        benchmark: pd.Series | pd.DataFrame | None = None,
        sectors: Mapping[str, str] | None = None,
        market_caps: pd.DataFrame | None = None,
        fundamentals: Mapping[str, pd.DataFrame] | None = None,
        market: MarketKind = "us",
    ) -> MarketPanel:
        """Build an aligned ``MarketPanel`` from ``{symbol: OHLCV DataFrame}``."""
        if not frames:
            raise ValueError("MarketPanel requires at least one symbol")

        sorted_symbols = sorted(str(sym) for sym in frames)
        cleaned = {sym: _extract_symbol_frame(frames[sym], sym) for sym in sorted_symbols}

        union_dates = cleaned[sorted_symbols[0]].index
        for sym in sorted_symbols[1:]:
            union_dates = union_dates.union(cleaned[sym].index)
        union_dates = union_dates.sort_values()

        def _assemble(field_name: str) -> pd.DataFrame:
            cols = {
                sym: (
                    cleaned[sym][field_name].reindex(union_dates)
                    if field_name in cleaned[sym].columns
                    else pd.Series(np.nan, index=union_dates, dtype=float)
                )
                for sym in sorted_symbols
            }
            return pd.DataFrame(cols, index=union_dates, dtype=float)

        def _align_matrix(matrix: pd.DataFrame) -> pd.DataFrame:
            mat = matrix.copy()
            mat.index = _normalize_index(mat.index)
            if not mat.index.is_monotonic_increasing:
                mat = mat.sort_index()
            if mat.index.has_duplicates:
                mat = mat[~mat.index.duplicated(keep="last")]
            return mat.reindex(index=union_dates, columns=sorted_symbols).astype(float)

        has_amount = any("amount" in df.columns for df in cleaned.values())
        amount_df = _assemble("amount") if has_amount else None
        aligned_mcap = _align_matrix(market_caps) if market_caps is not None else None
        aligned_fundamentals = (
            {str(k): _align_matrix(df) for k, df in fundamentals.items()} if fundamentals else {}
        )
        sector_map = {str(k): str(v) for k, v in (sectors or {}).items() if v}

        return cls(
            open=_assemble("open"),
            high=_assemble("high"),
            low=_assemble("low"),
            close=_assemble("close"),
            volume=_assemble("volume"),
            amount=amount_df,
            market_caps=aligned_mcap,
            fundamentals=aligned_fundamentals,
            benchmark_close=_align_series(benchmark, union_dates),
            benchmark_unaligned_close=(
                _align_series(benchmark, _normalize_index(benchmark.index).sort_values().unique())
                if benchmark is not None else None
            ),
            sectors=sector_map,
            market=market,
        )

    @classmethod
    def from_symbol_histories(
        cls,
        histories: Mapping[str, Mapping[str, Any]],
        *,
        benchmark_history: Mapping[str, Any] | None = None,
        sectors: Mapping[str, str] | None = None,
        market_caps: pd.DataFrame | None = None,
        fundamentals: Mapping[str, pd.DataFrame] | None = None,
        market: MarketKind = "us",
    ) -> MarketPanel:
        """Adapt fetcher-style ``{symbol: {"dates": [...], "close": [...], ...}}`` dicts."""
        if not histories:
            raise ValueError("MarketPanel requires at least one symbol")

        frames: dict[str, pd.DataFrame] = {}
        for symbol, hist in histories.items():
            dates = hist.get("dates") or []
            closes = hist.get("close") or []
            if not dates or not closes:
                raise ValueError(f"Empty history payload for symbol {symbol!r}")
            payload: dict[str, Any] = {
                "Open": hist.get("open") or closes,
                "High": hist.get("high") or closes,
                "Low": hist.get("low") or closes,
                "Close": closes,
                "Volume": hist.get("volume") or [0.0] * len(closes),
            }
            if hist.get("amount") is not None:
                payload["Amount"] = hist["amount"]
            frames[symbol] = pd.DataFrame(payload, index=pd.to_datetime(dates))

        benchmark: pd.Series | None = None
        if benchmark_history and benchmark_history.get("dates") and benchmark_history.get("close"):
            benchmark = pd.Series(
                benchmark_history["close"],
                index=pd.to_datetime(benchmark_history["dates"]),
                dtype=float,
            )

        return cls.from_symbol_frames(
            frames,
            benchmark=benchmark,
            sectors=sectors,
            market_caps=market_caps,
            fundamentals=fundamentals,
            market=market,
        )

    def returns(self) -> pd.DataFrame:
        """Daily close-to-close simple returns (no forward-fill across missing bars)."""
        return self.close.pct_change()

    def forward_returns(
        self,
        horizon: int = 1,
        *,
        execution: Literal["next_open", "close"] = "next_open",
    ) -> pd.DataFrame:
        """Forward returns aligned to signal date ``t`` with zero look-ahead.

        - ``next_open`` (default): signal formed at bar ``t`` close enters at
          ``t+1`` open and exits at ``t+1+horizon`` open.
        - ``close``: diagnostic close-to-close forward return ``close[t+h]/close[t]-1``.
        """
        if horizon <= 0:
            raise ValueError(f"horizon must be a positive integer, got {horizon}")
        if execution == "next_open":
            entry = self.open.shift(-1)
            exit_ = self.open.shift(-(horizon + 1))
            with np.errstate(divide="ignore", invalid="ignore"):
                return (exit_ / entry) - 1.0
        if execution == "close":
            exit_ = self.close.shift(-horizon)
            with np.errstate(divide="ignore", invalid="ignore"):
                return (exit_ / self.close) - 1.0
        raise ValueError(f"Unknown execution mode: {execution!r}")

    def tradable_mask(self) -> pd.DataFrame:
        """Boolean frame: True where symbol has finite positive open/close and volume > 0."""
        finite_open = np.isfinite(self.open) & (self.open > 0)
        finite_close = np.isfinite(self.close) & (self.close > 0)
        active_vol = np.isfinite(self.volume) & (self.volume > 0)
        return (finite_open & finite_close & active_vol).astype(bool)

    def limit_up_mask(self, *, tolerance: float = 0.002, last_bar: bool = False) -> pd.DataFrame:
        """Boolean frame: True on CN bars locked at limit-up from the open.

        ``last_bar`` returns the last bar alone, which is all a signal that reads
        the latest bar needs.
        """
        return self._price_limit_mask(direction="up", tolerance=tolerance, last_bar=last_bar)

    def limit_down_mask(self, *, tolerance: float = 0.002, last_bar: bool = False) -> pd.DataFrame:
        """Boolean frame: True on CN bars locked at limit-down from the open."""
        return self._price_limit_mask(direction="down", tolerance=tolerance, last_bar=last_bar)

    def _price_limit_mask(
        self,
        *,
        direction: Literal["up", "down"],
        tolerance: float,
        last_bar: bool = False,
    ) -> pd.DataFrame:
        columns = self.close.columns
        rows = self.dates[-1:] if last_bar else self.dates
        result = pd.DataFrame(False, index=rows, columns=columns, dtype=bool)
        if self.market == "us" or self.market == "hk":
            return result

        # The close before each bar, carried over a suspended one; the first bar of the
        # panel has none.
        if last_bar:
            before = (
                self.close.ffill().iloc[[-2]]
                if len(self.dates) >= 2
                else pd.DataFrame(np.nan, index=self.dates[-1:], columns=columns)
            )
        else:
            before = self.close.ffill().shift(1)
        # One pass per board limit: the rule is the same for every name on a board.
        boards: dict[float, list[str]] = {}
        for symbol in self.symbols:
            limit = cn_price_limit_pct(symbol)
            if limit is not None:
                boards.setdefault(limit, []).append(symbol)
        for limit, names in boards.items():
            pc = before[names].to_numpy(dtype=float)
            op = self.open.loc[rows, names].to_numpy(dtype=float)
            valid = np.isfinite(pc) & (pc > 0) & np.isfinite(op) & (op > 0)
            if direction == "up":
                extreme = self.low.loc[rows, names].to_numpy(dtype=float)
                at_limit = op >= pc * (1.0 + limit - tolerance)
                locked = np.isfinite(extreme) & (extreme >= op * (1.0 - 1e-6))
            else:
                extreme = self.high.loc[rows, names].to_numpy(dtype=float)
                at_limit = op <= pc * (1.0 - limit + tolerance)
                locked = np.isfinite(extreme) & (extreme <= op * (1.0 + 1e-6))
            result.loc[rows, names] = valid & at_limit & locked
        return result

    def dollar_volume(self) -> pd.DataFrame:
        """Daily traded value: exact ``amount`` where available, else ``close * volume``."""
        fallback = self.close * self.volume
        fallback = fallback.where(np.isfinite(fallback) & (fallback > 0))
        if self.amount is None:
            return fallback
        valid_amount = np.isfinite(self.amount) & (self.amount > 0)
        return self.amount.where(valid_amount, fallback)

    def adv(self, window: int = 20, *, min_periods: int = 5) -> pd.DataFrame:
        """Trailing average daily dollar volume."""
        if window <= 0:
            raise ValueError("window must be positive")
        return self.dollar_volume().rolling(window=window, min_periods=min_periods).mean()

    def rebalance_dates(
        self,
        freq: RebalanceFreq = "monthly",
        *,
        start_offset: int = 0,
    ) -> pd.DatetimeIndex:
        """Deterministic rebalance dates chosen strictly from actual panel trading dates."""
        if start_offset < 0:
            raise ValueError("start_offset must be non-negative")
        active = self.dates[start_offset:]
        if len(active) == 0:
            return pd.DatetimeIndex([])

        if isinstance(freq, int) and not isinstance(freq, bool):
            if freq <= 0:
                raise ValueError("Integer rebalance frequency must be >= 1")
            return active[::freq]

        if freq == "daily":
            return active
        if freq == "monthly":
            periods = active.to_period("M")
            last_in_month = active.to_series().groupby(periods).last()
            return pd.DatetimeIndex(last_in_month.to_numpy())
        if freq in ("weekly", "biweekly"):
            iso = active.isocalendar()
            last_in_week = (
                active.to_series()
                .groupby([iso["year"].to_numpy(), iso["week"].to_numpy()], sort=True)
                .last()
            )
            weekly = pd.DatetimeIndex(last_in_week.to_numpy())
            return weekly if freq == "weekly" else weekly[::2]

        raise ValueError(f"Unsupported rebalance frequency: {freq!r}")

    def slice_until(self, as_of: str | pd.Timestamp) -> MarketPanel:
        """Return a point-in-time panel containing only bars ``<= as_of``."""
        return self.slice_range(start=None, end=as_of)

    def slice_range(
        self,
        start: str | pd.Timestamp | None,
        end: str | pd.Timestamp | None,
    ) -> MarketPanel:
        """Return a new ``MarketPanel`` restricted to ``[start, end]``."""
        mask = pd.Series(True, index=self.dates)
        if start is not None:
            mask &= self.dates >= _normalize_timestamp(start)
        if end is not None:
            mask &= self.dates <= _normalize_timestamp(end)
        idx = self.dates[mask.to_numpy()]
        if len(idx) == 0:
            raise ValueError("Slice produced an empty MarketPanel")

        return MarketPanel(
            open=self.open.loc[idx].copy(),
            high=self.high.loc[idx].copy(),
            low=self.low.loc[idx].copy(),
            close=self.close.loc[idx].copy(),
            volume=self.volume.loc[idx].copy(),
            amount=self.amount.loc[idx].copy() if self.amount is not None else None,
            market_caps=self.market_caps.loc[idx].copy() if self.market_caps is not None else None,
            fundamentals={k: df.loc[idx].copy() for k, df in self.fundamentals.items()},
            benchmark_close=(
                self.benchmark_close.loc[idx].copy() if self.benchmark_close is not None else None
            ),
            sectors=dict(self.sectors),
            market=self.market,
            benchmark_unaligned_close=(
                self.benchmark_unaligned_close.loc[:idx[-1]].copy()
                if self.benchmark_unaligned_close is not None else None
            ),
        )

    def content_hash(self) -> str:
        """Deterministic SHA-256 fingerprint of symbols, dates, OHLCV, and PIT matrices."""
        hasher = hashlib.sha256()
        hasher.update(self.market.encode("utf-8"))
        hasher.update(",".join(self.symbols).encode("utf-8"))
        hasher.update(",".join(d.isoformat() for d in self.dates).encode("utf-8"))
        for name in _REQUIRED_OHLCV:
            arr = getattr(self, name).to_numpy(dtype=np.float64, copy=True)
            # Normalize NaN bit patterns for cross-platform hash stability.
            arr[np.isnan(arr)] = np.nan
            hasher.update(arr.tobytes())
        if self.market_caps is not None:
            hasher.update(b"market_caps")
            arr = self.market_caps.to_numpy(dtype=np.float64, copy=True)
            arr[np.isnan(arr)] = np.nan
            hasher.update(arr.tobytes())
        if self.benchmark_unaligned_close is not None:
            hasher.update(b"benchmark_unaligned_close")
            hasher.update(",".join(d.isoformat() for d in self.benchmark_unaligned_close.index).encode())
            arr = self.benchmark_unaligned_close.to_numpy(dtype=np.float64, copy=True)
            arr[np.isnan(arr)] = np.nan
            hasher.update(arr.tobytes())
        for fund_name in sorted(self.fundamentals):
            hasher.update(f"fund:{fund_name}".encode())
            arr = self.fundamentals[fund_name].to_numpy(dtype=np.float64, copy=True)
            arr[np.isnan(arr)] = np.nan
            hasher.update(arr.tobytes())
        return hasher.hexdigest()
