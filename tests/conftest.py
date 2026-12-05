"""Pytest configuration and fixtures."""

from collections.abc import Iterator
from unittest import mock

import pytest


@pytest.fixture(autouse=True, scope="session")
def _isolated_market_store(tmp_path_factory: pytest.TempPathFactory) -> Iterator[None]:
    """No test reads or writes the developer's own market data store.

    ``MarketDataStore()`` without a path resolves the module default when it is
    built, so redirecting that default for the whole session keeps every store a
    test builds implicitly inside a temporary directory.
    """
    import app.quant.data.store as store_mod

    redirect = tmp_path_factory.mktemp("market_store") / "quant_market.db"
    with mock.patch.object(store_mod, "DEFAULT_MARKET_STORE_PATH", redirect):
        yield


@pytest.fixture(autouse=True)
def _isolated_provider_backoff() -> Iterator[None]:
    """No test inherits a paused data leg from the test before it.

    The provider back-off state is process-wide, and many existing tests raise
    a connection-level error for a data source to exercise a fallback — the
    same signal that pauses a leg in production.
    """
    from app.tools.data.provider_backoff import reset_provider_backoff

    reset_provider_backoff()
    yield
    reset_provider_backoff()


@pytest.fixture
def sample_symbols():
    """Sample stock symbols for testing."""
    return ["AAPL", "MSFT", "GOOGL"]


@pytest.fixture
def sample_state(sample_symbols):
    """Sample agent state for testing."""
    from app.orchestration.state import create_initial_state

    return create_initial_state(
        query="Test analysis",
        symbols=sample_symbols,
        max_retries=3,
        timeout_per_agent=300,
    )
