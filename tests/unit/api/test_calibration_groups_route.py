"""The grouped calibration route is separate from the aggregate legacy route."""

from fastapi import FastAPI
from fastapi.testclient import TestClient

import app.api.routes.history as history


def test_route_wires_grouped_results_and_validates_horizon(monkeypatch):
    calls = []

    async def evaluate(*, horizon_bars, limit):
        calls.append((horizon_bars, limit))
        return {"method": "legacy_calibration_by_source_and_formula", "groups": []}

    monkeypatch.setattr(history, "evaluate_calibration_groups", evaluate)
    app = FastAPI()
    app.include_router(history.router, prefix="/api/history")
    client = TestClient(app)
    response = client.get("/api/history/ic/calibration/groups?horizon_bars=10&limit=25")
    assert response.status_code == 200
    assert response.json()["method"] == "legacy_calibration_by_source_and_formula"
    assert calls == [(10, 25)]
    assert client.get("/api/history/ic/calibration/groups?horizon_bars=0").status_code == 422
