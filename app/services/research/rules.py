"""Point-in-time evaluation of user-confirmed research rules."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Protocol


class EvidenceProvider(Protocol):
    def get_evidence(self, market: str, symbol: str, rule: dict) -> dict | None: ...


class InMemoryEvidenceProvider:
    def __init__(self, evidence: dict):
        self.evidence = evidence

    def get_evidence(self, market: str, symbol: str, rule: dict) -> dict | None:
        return self.evidence.get((market, symbol, rule.get("metric"), rule.get("target_period")))


provider: EvidenceProvider | None = None


def _time(value):
    if isinstance(value, datetime):
        return value.astimezone(UTC)
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(UTC)


def evaluate(rule_version, evidence, *, now, lineage_versions, watch_created_at):
    """Evaluate against the version effective at the first disclosure, without rounding."""
    def result(outcome, reason=None, difference=None):
        return {"outcome": outcome, "difference": difference, "reason": reason}

    deadline = rule_version.get("deadline_at")
    expired = deadline is not None and now > _time(deadline)
    if evidence is None or not evidence.get("disclosed_at"):
        return result("expired_unverifiable" if expired else "waiting_disclosure", "not_disclosed")
    disclosed = _time(evidence.get("first_disclosed_at") or evidence["disclosed_at"])
    if disclosed > now:
        return result("expired_unverifiable" if expired else "waiting_disclosure", "not_disclosed")
    # This reading's own disclosure and the time it was obtained are each held
    # to now: a revision the source dates after now is not evidence yet, and a
    # reading obtained before it was disclosed cannot attest to it.
    version_disclosed = _time(evidence["disclosed_at"])
    if version_disclosed > now:
        return result("expired_unverifiable" if expired else "waiting_disclosure", "revision_not_yet_visible")
    precision = evidence.get("first_disclosed_at_precision", evidence.get("disclosed_at_precision"))
    if precision == "date" and any(
        disclosed - timedelta(days=1) <= _time(v["effective_from"]) < disclosed
        for v in lineage_versions
    ):
        return result("basis_conflict", "ambiguous_disclosure_time")
    versions = [v for v in lineage_versions if _time(v["effective_from"]) <= disclosed]
    if _time(watch_created_at) > disclosed or not versions:
        return result("watched_after_disclosure", "after_disclosure")
    rule = max(versions, key=lambda v: (_time(v["effective_from"]), v.get("version", 0)))
    if rule.get("target_period") and evidence.get("target_period") != rule["target_period"]:
        return result("expired_unverifiable" if expired else "waiting_disclosure", "period_mismatch")
    if evidence.get("obtained_at") and not version_disclosed <= _time(evidence["obtained_at"]) <= now:
        return result("expired_unverifiable" if expired else "insufficient_data", "not_obtained")
    if evidence.get("conflict"):
        return result("basis_conflict", "source_conflict")
    for field in ("unit", "basis"):
        if rule.get(field) and evidence.get(field) != rule[field]:
            return result("basis_conflict", f"{field}_mismatch")
    if evidence.get("metric") != rule.get("metric") or evidence.get("value") is None:
        return result("expired_unverifiable" if expired else "insufficient_data", "metric_missing")
    try:
        value = Decimal(str(evidence["value"]))
        threshold = Decimal(str(rule["threshold"]))
        if not value.is_finite() or not threshold.is_finite():
            raise InvalidOperation
        difference = value - threshold
        matched = {">=": value >= threshold, ">": value > threshold,
                   "<=": value <= threshold, "<": value < threshold,
                   "==": value == threshold}[rule["operator"]]
    except (InvalidOperation, KeyError, TypeError, ValueError):
        return result("expired_unverifiable" if expired else "insufficient_data", "invalid_metric")
    return result("met" if matched else "not_met", difference=str(difference))
