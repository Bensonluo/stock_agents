"""Synthetic, isolated checks for saved plans."""

import sqlite3
from datetime import UTC, datetime

import pytest

from app.quant.plans.experiments import get_experiment, store_experiment
from app.quant.plans.service import PlanError, add_version, create_plan
from app.storage.schema_plans import PLANS_SCHEMA_SQL

NOW = datetime(2026, 1, 1, tzinfo=UTC)


def test_plan_versions_survive_reopen_without_inheriting_performance(tmp_path):
    path = tmp_path / "plans.db"
    conn = sqlite3.connect(path)
    conn.executescript(PLANS_SCHEMA_SQL)
    source = store_experiment(conn, "local", "fixed_combination", {"rebalance_freq": "monthly"},
                              {"metrics": {"return": 0.1}}, NOW)
    plan = create_plan(conn, "local", "组合", source["id"], None, "key", NOW)
    updated = add_version(conn, "local", plan["id"], 1, {"rebalance_freq": "weekly"}, NOW)
    assert updated["versions"][1]["performance"] is None
    assert updated["versions"][1]["diff_from_previous"]["rebalance_freq"]["before"] == "monthly"
    conn.close()
    conn = sqlite3.connect(path)
    assert get_experiment(conn, "local", source["id"]) == source
    assert create_plan(conn, "local", "组合", source["id"], None, "key", NOW)["versions"][0]["performance"] == {"return": "0.1"}
    with pytest.raises(PlanError, match="stale_version"):
        add_version(conn, "local", plan["id"], 1, {}, NOW)
    with pytest.raises(PlanError, match="idempotency_key_reused"):
        create_plan(conn, "local", "另一组合", source["id"], None, "key", NOW)
    conn.close()


def test_walkforward_composite_maps_to_its_fixed_sleeves_and_allocation():
    conn = sqlite3.connect(":memory:")
    conn.executescript(PLANS_SCHEMA_SQL)
    source = store_experiment(conn, "local", "walk_forward",
                              {"symbols": ["AAA"], "candidates": ["multi_hrp@buffer=0.5"]},
                              {"oos_metrics": {"return": 0.3}}, NOW)
    plan = create_plan(conn, "local", "组合", source["id"], "multi_hrp@buffer=0.5", "key", NOW)
    params = plan["versions"][0]["params"]
    assert params["allocation_method"] == "hrp"
    assert params["strategies"] == ["cross_sectional", "dual_momentum", "mean_reversion", "defensive"]
    assert params["selection_buffer"] == "0.5"
    assert plan["versions"][0]["performance"] is None
    conn.close()


def test_walkforward_candidate_does_not_inherit_stitched_performance():
    conn = sqlite3.connect(":memory:")
    conn.executescript(PLANS_SCHEMA_SQL)
    source = store_experiment(conn, "local", "walk_forward",
                              {"symbols": ["AAA"], "candidates": ["defensive"]},
                              {"oos_metrics": {"return": 0.3}}, NOW)
    plan = create_plan(conn, "local", "草稿", source["id"], "defensive", "key", NOW)
    assert plan["versions"][0]["performance"] is None
    assert plan["versions"][0]["params"]["strategies"] == ["defensive"]
    conn.close()
