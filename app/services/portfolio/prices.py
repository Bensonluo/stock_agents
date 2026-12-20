"""Price and instrument metadata boundary for portfolio risk calculations."""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Protocol

import pandas as pd


@dataclass(frozen=True)
class Instrument:
    market: str
    currency: str
    sector: str | None = None


@dataclass
class PriceSnapshot:
    prices: pd.DataFrame = field(default_factory=pd.DataFrame)
    as_of: dict[str, str | None] = field(default_factory=dict)
    reason: str | None = None


class PriceProvider(Protocol):
    def instrument(self, symbol: str, *, now: datetime) -> Instrument | None: ...

    def history(self, symbols: list[str], window_days: int, *, now: datetime) -> PriceSnapshot: ...


class UnavailablePriceProvider:
    def instrument(self, symbol: str, *, now: datetime) -> Instrument | None:
        return None

    def history(self, symbols: list[str], window_days: int, *, now: datetime) -> PriceSnapshot:
        return PriceSnapshot(reason="price_provider_unavailable")


@dataclass
class FixedSamplePriceProvider:
    instruments: dict[str, Instrument]
    snapshot: PriceSnapshot

    def instrument(self, symbol: str, *, now: datetime) -> Instrument | None:
        return self.instruments.get(symbol)

    def history(self, symbols: list[str], window_days: int, *, now: datetime) -> PriceSnapshot:
        prices = self.snapshot.prices
        if isinstance(prices.index, pd.DatetimeIndex):
            cutoff = pd.Timestamp(now)
            if prices.index.tz is None:
                cutoff = cutoff.tz_convert("UTC").tz_localize(None)
            prices = prices.loc[prices.index <= cutoff].sort_index()
        return PriceSnapshot(prices=prices, as_of=self.snapshot.as_of, reason=self.snapshot.reason)
