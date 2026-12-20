"""Point-in-time evidence providers for research checks."""

from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta
from decimal import Decimal
from typing import Literal, Protocol
from zoneinfo import ZoneInfo

from app.analysis.fundamental.single_quarter import build_evidence_records
from app.tools.data.cn_quarterly import AkShareQuarterlyProvider, QuarterlyProvider

SHANGHAI = ZoneInfo("Asia/Shanghai")
NOT_COMPARABLE = {"source_conflict", "revision_conflict", "unit_mismatch", "scope_mismatch"}


@dataclass(frozen=True)
class ProviderResult:
    evidence: list[dict]
    status: Literal["ok", "unavailable", "error"]
    reason: str | None = None


class EvidenceProvider(Protocol):
    def latest(self, symbol: str, *, at: datetime) -> ProviderResult: ...
    def availability(self, symbol: str) -> Literal["available", "unavailable"]: ...


def disclosure_moment(value: str | None) -> tuple[str | None, str | None]:
    """The instant a disclosure time states, and the precision it was stated at.

    An announcement date alone does not say when in its day the statement became
    public, so it reads as visible only from the start of the following day in
    the source's own zone (an A-share announcement: Asia/Shanghai); a time
    without a zone is read as UTC as before.
    """
    if not value:
        return None, None
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if "T" not in value:
        following = datetime.combine(parsed.date() + timedelta(days=1), time.min, tzinfo=SHANGHAI)
        return following.astimezone(UTC).isoformat(), "date"
    aware = parsed.replace(tzinfo=UTC) if parsed.tzinfo is None else parsed
    return aware.astimezone(UTC).isoformat(), "instant"


def _time(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(UTC)


def _state_previous_quarter(
    record: dict, previous: dict | None, previous_period: str, periods: set[str]
) -> None:
    """State this quarter against the previous one, or why it cannot.

    The previous quarter counts only as a reading that was visible at the check
    time (a revision dated later is not evidence yet), read from the same
    statements and itself a comparable value; the page reads the difference the
    check saved instead of rebuilding it from another check.
    """
    fields = record.get("raw_fields") or {}
    value = record.get("value")
    reason = None
    if previous is None:
        reason = "not_visible_at_check" if previous_period in periods else "first_quarter_of_record"
    elif (
        previous["conflict"]
        or previous["quality_status"] != "ok"
        or previous["value"] is None
        or record["conflict"]
        or record["quality_status"] != "ok"
        or value is None
        or any(previous.get(key) != fields.get(key) for key in ("unit", "currency", "scope"))
    ):
        reason = "not_comparable"
    record["previous_quarter_unavailable"] = reason
    record["previous_quarter_difference"] = (
        str(Decimal(value) - Decimal(previous["value"])) if reason is None else None
    )
    record["previous_quarter"] = (
        {
            "period": previous_period,
            "value": previous["value"],
            "revision": previous["revision"],
            "disclosed_at": previous["disclosed_at"],
        }
        if reason is None
        else None
    )


class QuarterlyEvidenceProvider:
    def __init__(self, provider: QuarterlyProvider):
        self.provider = provider

    def availability(self, symbol: str) -> Literal["available", "unavailable"]:
        from app.config import get_settings

        if (
            isinstance(self.provider, AkShareQuarterlyProvider)
            and not get_settings().akshare_enabled
        ):
            return "unavailable"
        return "available"

    def latest(self, symbol: str, *, at: datetime) -> ProviderResult:
        try:
            result = self.provider.fetch(symbol, periods=[])
        except Exception:
            return ProviderResult([], "error", "provider_error")
        if result.status != "ok":
            return ProviderResult([], result.status, result.reason or "provider_unavailable")
        records = build_evidence_records(result, now=at)
        first: dict[str, str] = {}
        # The latest reading of each period that was visible when it was read.
        visible: dict[str, dict] = {}
        periods: set[str] = set()
        for record in records:
            record["disclosed_at"], record["disclosed_at_precision"] = disclosure_moment(
                record.get("disclosed_at")
            )
            period = record["period"]
            periods.add(period)
            if record["disclosed_at"] and period not in first:
                first[period] = record["disclosed_at"]
            record["target_period"] = period
            record["first_disclosed_at"] = first.get(period)
            record["revision"] = record["source_ref"]
            record["conflict"] = record["quality_status"] in NOT_COMPARABLE
            year, quarter = int(period[:4]), int(period[-1])
            previous_period = f"{year}Q{quarter - 1}" if quarter > 1 else f"{year - 1}Q4"
            _state_previous_quarter(record, visible.get(previous_period), previous_period, periods)
            if record["disclosed_at"] and _time(record["disclosed_at"]) <= at:
                visible[period] = {
                    "value": record.get("value"),
                    "revision": record["revision"],
                    "disclosed_at": record["disclosed_at"],
                    "conflict": record["conflict"],
                    "quality_status": record["quality_status"],
                    **{
                        key: (record.get("raw_fields") or {}).get(key)
                        for key in ("unit", "currency", "scope")
                    },
                }
        return ProviderResult(records, "ok")


REGISTRY: dict[str, EvidenceProvider] = {
    "gross_margin_sq": QuarterlyEvidenceProvider(AkShareQuarterlyProvider()),
}


def register_evidence_provider(metric: str, provider: EvidenceProvider) -> None:
    REGISTRY[metric] = provider
