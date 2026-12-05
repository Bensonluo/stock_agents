"""Route test: /api/monitoring/data-sources exposes the provider counters.

Same isolated-app fixture pattern as the backtest API tests — the router
under test is mounted alone so no other route's dependencies leak in.
"""

from __future__ import annotations

from datetime import datetime

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import app.api.routes.monitoring as monitoring_route
from app.tools.data.provider_backoff import (
    note_provider_failure,
    provider_leg_open,
    reset_provider_backoff,
)
from app.tools.data.provider_health import record_provider_outcome, reset_provider_health


@pytest.fixture(autouse=True)
def _isolated_counters():
    reset_provider_health()
    reset_provider_backoff()
    yield
    reset_provider_health()
    reset_provider_backoff()


@pytest.fixture
def client() -> TestClient:
    app = FastAPI()
    app.include_router(monitoring_route.router, prefix="/api/monitoring")
    return TestClient(app)


def test_data_sources_returns_snapshot_shape(client: TestClient) -> None:
    record_provider_outcome("yfinance", "ok")
    record_provider_outcome("akshare-cn", "fail", "boom")

    response = client.get("/api/monitoring/data-sources")

    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"providers", "generated_at", "backoff"}
    assert body["providers"]["yfinance"]["ok"] == 1
    assert body["providers"]["akshare-cn"]["fail"] == 1
    assert body["providers"]["akshare-cn"]["last_error"] == "boom"
    assert body["backoff"] == {}  # a call counter is not a pause


def test_data_sources_empty_snapshot_is_still_200(client: TestClient) -> None:
    response = client.get("/api/monitoring/data-sources")

    assert response.status_code == 200
    assert response.json()["providers"] == {}


def test_data_sources_reports_a_leg_paused_by_the_back_off(client: TestClient) -> None:
    for _ in range(3):
        note_provider_failure("yfinance-hist", ConnectionError("connection dropped"))
    assert provider_leg_open("yfinance-hist") is False  # one skipped attempt

    body = client.get("/api/monitoring/data-sources").json()

    row = body["backoff"]["yfinance-hist"]
    assert set(row) == {
        "state",
        "paused_until",
        "cooldown_seconds",
        "consecutive_failures",
        "escalations",
        "skipped",
    }
    assert row["state"] == "paused"
    assert row["skipped"] == 1
    datetime.fromisoformat(row["paused_until"])  # a browser can place it
    # A pause is not a call: the provider-health counters stay untouched.
    assert body["providers"] == {}


def test_a_leg_with_nothing_to_report_is_absent_from_the_back_off_block(
    client: TestClient,
) -> None:
    """One failure is below the threshold and is nothing to act on."""
    note_provider_failure("yfinance-hist", ConnectionError("connection dropped"))

    body = client.get("/api/monitoring/data-sources").json()

    assert body["backoff"] == {}


def test_monitoring_reset_returns_iso_timestamp(client: TestClient) -> None:
    """POST /reset once bound its timestamp field to the module logger object,
    which jsonable_encoder cannot serialize -- the endpoint 500ed on every
    call. The timestamp must be a parseable ISO string."""
    response = client.post("/api/monitoring/reset")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "reset"
    datetime.fromisoformat(body["timestamp"])
