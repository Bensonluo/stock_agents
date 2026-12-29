"""Cumulative A-share income statements; no implicit disclosure or unit assumptions."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any, Literal, Protocol
from zoneinfo import ZoneInfo

import akshare as ak
import pandas as pd

from app.config import get_settings
from app.tools.data.cn_statements import LEG, _sina_symbol
from app.tools.data.provider_backoff import (
    note_provider_failure,
    note_provider_result,
    provider_leg_open,
)
from app.tools.data.provider_health import record_provider_outcome


@dataclass(frozen=True)
class CumulativeStatement:
    symbol: str
    period_end: date
    fiscal_year: int
    quarter: int
    revenue: Decimal | None
    operating_cost: Decimal | None
    unit: str | None
    currency: str | None
    scope: str | None
    revision: str | None
    disclosed_at: str | None
    source: str
    raw_fields: dict[str, Any] = field(default_factory=dict)
    disclosure_precision: str = "date_only"
    revision_of: str | None = None
    obtained_at: str | None = None

    @property
    def period(self) -> str:
        return f"{self.fiscal_year}Q{self.quarter}"


@dataclass(frozen=True)
class ProviderResult:
    statements: list[CumulativeStatement]
    status: Literal["ok", "unavailable", "error"]
    reason: str | None = None


class QuarterlyProvider(Protocol):
    def fetch(self, symbol: str, *, periods: list[str]) -> ProviderResult: ...


class FixedSampleProvider:
    """Synthetic roadmap values, never an actual company statement."""

    def __init__(self, result: ProviderResult | None = None):
        self.result = result

    def fetch(self, symbol: str, *, periods: list[str]) -> ProviderResult:
        if self.result is not None:
            return ProviderResult(
                [s for s in self.result.statements if s.symbol == symbol and (not periods or s.period in periods)],
                self.result.status, self.result.reason,
            )
        rows = [(1, "100", "68.2"), (2, "200", "136.1"), (3, "300", "207.7")]
        statements = [CumulativeStatement(symbol, date(2026, q * 3, (31, 30, 30)[q - 1]),
                      2026, q, Decimal(revenue), Decimal(cost), "元", "CNY", "合并", "initial",
                      None, "fixed_sample") for q, revenue, cost in rows]
        return ProviderResult([s for s in statements if not periods or s.period in periods], "ok")


def _decimal(value: Any) -> Decimal | None:
    if value is None or isinstance(value, bool) or pd.isna(value):
        return None
    try:
        number = Decimal(str(value).replace(",", ""))
    except (InvalidOperation, ValueError):
        return None
    return number if number.is_finite() else None


def _date(value: Any) -> date | None:
    if value is None or pd.isna(value):
        return None
    try:
        return pd.to_datetime(str(value), format="%Y%m%d" if str(value).isdigit() else None).date()
    except (ValueError, TypeError, OverflowError):
        return None


def _moment(value: Any) -> tuple[date | None, str | None, str]:
    """(announcement day, disclosure time, precision) a 公告日期 field states.

    A bare date (``20260801`` or ``2026-08-01``) says nothing about the hour, so
    the statement keeps the date and states that precision; a field that carries
    a time of day is kept to the minute in the exchange's zone.
    """
    day = _date(value)
    if day is None:
        return None, None, "date_only"
    text = str(value).strip()
    if text.isdigit():
        return day, day.isoformat(), "date_only"
    try:
        stamp = pd.to_datetime(text)
    except (ValueError, TypeError, OverflowError):
        return day, day.isoformat(), "date_only"
    if isinstance(stamp, pd.Timestamp) and (stamp.hour or stamp.minute or stamp.second):
        local = stamp.tz_localize(ZoneInfo("Asia/Shanghai")) if stamp.tzinfo is None else stamp
        return day, local.isoformat(), "instant"
    return day, day.isoformat(), "date_only"


def statements_from_frame(symbol: str, frame: pd.DataFrame) -> list[CumulativeStatement]:
    """Parse explicit Sina fields; absent unit, currency and scope remain unknown."""
    result = []
    for row in frame.to_dict("records"):
        period_end = _date(row.get("报告日"))
        if period_end is None or (period_end.month, period_end.day) not in {
            (3, 31), (6, 30), (9, 30), (12, 31)
        }:
            continue
        raw_unit = row.get("单位")
        unit = str(raw_unit) if raw_unit is not None and pd.notna(raw_unit) else None
        factor = Decimal(10000) if unit == "万元" else Decimal(1)
        revenue = _decimal(row.get("营业总收入"))
        cost = _decimal(row.get("营业成本"))
        announced, disclosed_at, precision = _moment(row.get("公告日期", row.get("公告日")))
        raw_currency = row.get("币种")
        raw_scope = row.get("报表类型", row.get("合并范围"))
        revision = row.get("修订版本")
        result.append(CumulativeStatement(
            symbol=symbol, period_end=period_end, fiscal_year=period_end.year,
            quarter=period_end.month // 3,
            revenue=revenue * factor if revenue is not None else None,
            operating_cost=cost * factor if cost is not None else None,
            unit="元" if unit == "万元" else unit,
            currency=str(raw_currency) if raw_currency is not None and pd.notna(raw_currency) else None,
            scope=str(raw_scope) if raw_scope is not None and pd.notna(raw_scope) else None,
            revision=str(revision) if revision is not None and pd.notna(revision) else None,
            disclosed_at=disclosed_at,
            source="akshare_sina_income", raw_fields=row,
            disclosure_precision=precision,
        ))
    return sorted(result, key=lambda statement: statement.period_end)


class AkShareQuarterlyProvider:
    def fetch(self, symbol: str, *, periods: list[str]) -> ProviderResult:
        if not get_settings().akshare_enabled:
            return ProviderResult([], "unavailable", "akshare_disabled")
        if not provider_leg_open(LEG):
            return ProviderResult([], "unavailable", "provider_backoff")
        try:
            frame = ak.stock_financial_report_sina(stock=_sina_symbol(symbol), symbol="利润表")
            if frame is None or frame.empty:
                note_provider_result(LEG, "ok")
                record_provider_outcome(LEG, "ok")
                return ProviderResult([], "unavailable", "no_statements")
            rows = statements_from_frame(symbol, frame)
        except Exception as exc:
            note_provider_failure(LEG, exc)
            record_provider_outcome(LEG, "fail", type(exc).__name__)
            return ProviderResult([], "error", "provider_error")
        note_provider_result(LEG, "ok")
        record_provider_outcome(LEG, "ok")
        return ProviderResult([s for s in rows if not periods or s.period in periods], "ok")
