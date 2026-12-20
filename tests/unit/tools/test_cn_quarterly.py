from decimal import Decimal

import pandas as pd

from app.config import get_settings
from app.tools.data import cn_quarterly as quarterly


def test_fixed_sample_keeps_requested_periods():
    result = quarterly.FixedSampleProvider().fetch("sample", periods=["2026Q2"])
    assert result.status == "ok"
    assert result.statements[0].revenue == Decimal("200")


def test_sina_frozen_frame_keeps_all_quarters_and_explicit_units(monkeypatch):
    frame = pd.DataFrame({"报告日": ["20261231", "20260930", "20260630", "20260331"],
                          "营业总收入": [400, 300, 200, 100],
                          "营业成本": [280, 207.7, 136.1, 68.2],
                          "单位": ["万元"] * 4, "币种": ["CNY"] * 4,
                          "报表类型": ["合并"] * 4, "公告日期": ["20270401", None, None, None]})
    monkeypatch.setattr(get_settings(), "akshare_enabled", True)
    monkeypatch.setattr(quarterly.ak, "stock_financial_report_sina", lambda **kwargs: frame)
    result = quarterly.AkShareQuarterlyProvider().fetch("600000", periods=[])
    assert {s.quarter for s in result.statements} == {1, 2, 3, 4}
    q3 = next(s for s in result.statements if s.quarter == 3)
    assert q3.revenue == Decimal("3000000") and q3.operating_cost == Decimal("2077000.0")
    assert q3.disclosed_at is None and q3.disclosure_precision == "date_only"
    assert next(s for s in result.statements if s.quarter == 4).disclosed_at == "2027-04-01"


def test_missing_unit_and_scope_are_not_invented():
    frame = pd.DataFrame({"报告日": ["20260331"], "营业总收入": [100],
                          "营业成本": [68.2]})
    statement = quarterly.statements_from_frame("600000", frame)[0]
    assert statement.unit is None and statement.currency is None and statement.scope is None


def test_provider_backoff_and_empty_response_are_unavailable(monkeypatch):
    monkeypatch.setattr(get_settings(), "akshare_enabled", True)
    monkeypatch.setattr(quarterly, "provider_leg_open", lambda leg: False)
    provider = quarterly.AkShareQuarterlyProvider()
    assert provider.fetch("600000", periods=[]).reason == "provider_backoff"
    monkeypatch.setattr(quarterly, "provider_leg_open", lambda leg: True)
    monkeypatch.setattr(quarterly.ak, "stock_financial_report_sina", lambda **kwargs: pd.DataFrame())
    assert provider.fetch("600000", periods=[]).reason == "no_statements"


def test_provider_disabled_and_exception_are_distinct(monkeypatch):
    provider = quarterly.AkShareQuarterlyProvider()
    monkeypatch.setattr(get_settings(), "akshare_enabled", False)
    assert provider.fetch("600000", periods=[]).reason == "akshare_disabled"
    monkeypatch.setattr(get_settings(), "akshare_enabled", True)
    def fail(**kwargs):
        raise OSError("offline")
    monkeypatch.setattr(quarterly.ak, "stock_financial_report_sina", fail)
    result = provider.fetch("600000", periods=[])
    assert (result.status, result.reason) == ("error", "provider_error")

def test_an_announcement_time_is_kept_and_a_bare_date_states_its_precision():
    frame = pd.DataFrame({"报告日": ["20260331", "20260630", "20260930"],
                          "营业总收入": [100, 200, 300], "营业成本": [68.2, 136.1, 207.7],
                          "单位": ["元"] * 3, "币种": ["CNY"] * 3, "报表类型": ["合并"] * 3,
                          "公告日期": ["20260425", "2026-08-25 18:30:00", "2026-10-13 00:00:00"]})
    statements = {s.quarter: s for s in quarterly.statements_from_frame("600000", frame)}
    assert (statements[1].disclosed_at, statements[1].disclosure_precision) == ("2026-04-25", "date_only")
    assert (statements[2].disclosed_at, statements[2].disclosure_precision) == (
        "2026-08-25T18:30:00+08:00", "instant"
    )
    # A midnight stamp states a day, as a bare date does.
    assert (statements[3].disclosed_at, statements[3].disclosure_precision) == ("2026-10-13", "date_only")
