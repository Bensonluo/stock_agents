"""Fixtures of the data-tool tests."""

from collections.abc import Iterator

import pytest
import requests

import app.tools.data.fetcher as fetcher
from app.config import get_settings
from app.tools.data.provider_health import reset_provider_health
from tests.unit.tools.keyed_provider_support import AV_KEY, FINNHUB_KEY, network_closed


@pytest.fixture
def keyed_providers(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Alpha Vantage and Finnhub keyed with stand-ins, and no way to a network.

    ``requests.get`` fails the test. One that needs answers scripts its own
    stand-in over it; one that relies on a gate then asks nothing, also on a
    run where that gate does not exist yet.
    """
    settings = get_settings()
    monkeypatch.setattr(settings, "alpha_vantage_key", AV_KEY)
    monkeypatch.setattr(settings, "finnhub_enabled", True)
    monkeypatch.setattr(settings, "finnhub_api_key", FINNHUB_KEY)
    monkeypatch.setattr(requests, "get", network_closed)
    monkeypatch.setattr(fetcher, "_AV_COOLDOWN_UNTIL", 0.0)
    fetcher._cache.clear()
    reset_provider_health()
    yield
    fetcher._cache.clear()
    reset_provider_health()
