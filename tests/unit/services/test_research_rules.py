from datetime import UTC, datetime

import pytest

from app.services.research.rules import evaluate

NOW = datetime(2026, 12, 1, tzinfo=UTC)
RULE = {"kind": "metric", "metric": "gross_margin", "operator": ">=", "threshold": "0.30", "unit": "ratio", "basis": "consolidated", "effective_from": "2026-01-01T00:00:00+00:00"}
EVIDENCE = {"metric": "gross_margin", "value": "0.30", "unit": "ratio", "basis": "consolidated", "disclosed_at": "2026-10-01T00:00:00+00:00", "target_period": "2026Q3"}


def check(rule=RULE, evidence=EVIDENCE, created="2026-01-01T00:00:00+00:00", versions=None):
    return evaluate(rule, evidence, now=NOW, lineage_versions=versions or [rule], watch_created_at=created)


def test_equality_is_met_and_decimal_difference_preserves_precision():
    assert check()["outcome"] == "met"
    result = check(evidence={**EVIDENCE, "value": "0.299999"})
    assert (result["outcome"], result["difference"]) == ("not_met", "-0.000001")


@pytest.mark.parametrize(("evidence", "outcome", "reason"), [
    (None, "waiting_disclosure", "not_disclosed"),
    ({**EVIDENCE, "value": None}, "insufficient_data", "metric_missing"),
    ({**EVIDENCE, "unit": "percent"}, "basis_conflict", "unit_mismatch"),
    ({**EVIDENCE, "basis": "parent"}, "basis_conflict", "basis_mismatch"),
    ({**EVIDENCE, "conflict": True}, "basis_conflict", "source_conflict"),
])
def test_unusable_evidence_is_not_counted_as_a_direction(evidence, outcome, reason):
    result = check(evidence=evidence)
    assert (result["outcome"], result["reason"]) == (outcome, reason)


def test_expiry_and_watched_after_disclosure():
    assert check(rule={**RULE, "deadline_at": "2026-11-01T00:00:00+00:00"}, evidence=None)["outcome"] == "expired_unverifiable"
    assert check(created="2026-10-02T00:00:00+00:00")["outcome"] == "watched_after_disclosure"


def test_future_or_wrong_period_evidence_cannot_validate():
    rule = {**RULE, "target_period": "2026Q3"}
    assert check(rule=rule, evidence={**EVIDENCE, "target_period": "2026Q2"})["reason"] == "period_mismatch"
    assert check(evidence={**EVIDENCE, "obtained_at": "2027-01-01T00:00:00+00:00"})["reason"] == "not_obtained"


def test_disclosure_uses_previously_effective_rule_not_later_revision():
    later = {**RULE, "version": 2, "threshold": "0.28", "effective_from": "2026-10-02T00:00:00+00:00"}
    result = check(rule=later, evidence={**EVIDENCE, "value": "0.284"}, versions=[RULE, later])
    assert (result["outcome"], result["difference"]) == ("not_met", "-0.016")

def test_a_revision_dated_after_now_waits_and_a_reading_obtained_before_it_is_not_in_hand():
    revised = {**EVIDENCE, "first_disclosed_at": "2026-10-01T00:00:00+00:00",
               "disclosed_at": "2026-12-20T00:00:00+00:00"}
    result = check(evidence=revised)
    assert (result["outcome"], result["reason"]) == ("waiting_disclosure", "revision_not_yet_visible")
    # The period's first disclosure after now is still its own "not disclosed".
    first_later = {**revised, "first_disclosed_at": "2026-12-20T00:00:00+00:00"}
    assert check(evidence=first_later)["reason"] == "not_disclosed"
    # Obtained before this version was disclosed: the reading cannot attest to it.
    early = check(evidence={**EVIDENCE, "obtained_at": "2026-09-30T00:00:00+00:00"})
    assert (early["outcome"], early["reason"]) == ("insufficient_data", "not_obtained")
    # Obtained at the disclosure or after it, and before now: in hand.
    at_disclosure = check(evidence={**EVIDENCE, "obtained_at": "2026-10-01T00:00:00+00:00"})
    assert at_disclosure["outcome"] == "met"
