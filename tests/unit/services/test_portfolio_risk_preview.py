from datetime import UTC, datetime
from decimal import Decimal

import pandas as pd

from app.services.portfolio.prices import FixedSamplePriceProvider, PriceSnapshot
from app.services.portfolio.risk_preview import compare_risk


def test_cash_funded_addition_changes_sector_and_stress():
    positions = {"A": Decimal("0.2"), "B": Decimal("0.2"), "C": Decimal("0.3")}
    sectors = {"A": "industry", "B": "industry", "C": "other", "D": "industry"}
    dates = pd.date_range("2025-01-01", periods=65)
    prices = pd.DataFrame({name: [100 + i * (j + 1) for i in range(65)] for j, name in enumerate(sectors)}, index=dates)
    before, after, coverage = compare_risk(positions, {**positions, "D": Decimal("0.1")}, sectors, prices, [{"sector": "industry", "shock": "-0.1"}], 120)
    assert before["industry_weights"]["industry"] == "0.4"
    assert after["industry_weights"]["industry"] == "0.5"
    assert before["cash"] == "0.3" and after["cash"] == "0.2"
    assert before["stress_impacts"][0]["impact"] == "-0.04"
    assert after["stress_impacts"][0]["impact"] == "-0.05"
    assert coverage["common_valid_days"] == 64


def test_fixed_provider_excludes_prices_after_injected_clock():
    prices = pd.DataFrame({"A": [10, 11, 12]}, index=pd.date_range("2026-01-01", periods=3))
    provider = FixedSamplePriceProvider({}, PriceSnapshot(prices))
    snapshot = provider.history(["A"], 120, now=datetime(2026, 1, 2, tzinfo=UTC))
    assert list(snapshot.prices["A"]) == [10, 11]


def test_missing_price_and_fewer_than_sixty_returns_are_explicit():
    prices = pd.DataFrame({"A": range(100, 160)}, index=pd.date_range("2025-01-01", periods=60))
    before, after, coverage = compare_risk({"A": Decimal("0.4"), "B": Decimal("0.2")}, {"A": Decimal("0.4"), "B": Decimal("0.2")}, {"A": None, "B": "x"}, prices, [], 120)
    assert before["unclassified_share"] == "0.4"
    assert coverage["missing_prices"][0]["symbol"] == "B"
    assert before["volatility"] is None and after["correlation"] is None
    assert before["risk_unavailable_reason"] == "fewer_than_60_common_days"
