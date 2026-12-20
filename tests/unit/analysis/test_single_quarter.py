from dataclasses import replace
from datetime import UTC, date, datetime
from decimal import Decimal

import pytest

from app.analysis.fundamental.single_quarter import build_evidence_records, single_quarter
from app.tools.data.cn_quarterly import FixedSampleProvider, ProviderResult

NOW = datetime(2026, 12, 20, tzinfo=UTC)


def sample():
    return FixedSampleProvider().fetch("sample", periods=[]).statements


def test_roadmap_single_quarter_values_and_threshold():
    q1, q2, q3 = sample()
    values = [single_quarter(q1).value, single_quarter(q2, q1).value, single_quarter(q3, q2).value]
    assert values == [Decimal("0.318"), Decimal("0.321"), Decimal("0.284")]
    assert (values[2] - values[1]) * 100 == Decimal("-3.700")
    assert (values[2] - Decimal("0.30")) * 100 == Decimal("-1.600")
    assert (q3.revenue - q3.operating_cost) / q3.revenue != values[2]
    assert "单季" in build_evidence_records(ProviderResult([q1, q2, q3], "ok"), now=NOW)[-1]["basis"]


def test_fourth_quarter_uses_full_year_less_nine_months():
    _, _, q3 = sample()
    q4 = replace(q3, period_end=date(2026, 12, 31), quarter=4,
                 revenue=Decimal("420"), operating_cost=Decimal("280"))
    reading = single_quarter(q4, q3)
    assert (reading.revenue, reading.cost) == (Decimal("120"), Decimal("72.3"))


@pytest.mark.parametrize(("mutation", "expected"), [
    ({"operating_cost": None}, "missing_cost"),
    ({"revenue": None}, "missing_cumulative"),
    ({"period_end": date(2025, 6, 30)}, "misaligned_period"),
    ({"revenue": Decimal("100")}, "non_positive_revenue"),
    ({"unit": "万元"}, "unit_mismatch"),
    ({"scope": "母公司"}, "scope_mismatch"),
])
def test_invalid_inputs_never_produce_a_margin(mutation, expected):
    q1, q2, _ = sample()
    reading = single_quarter(replace(q2, **mutation), q1)
    assert reading.reason == expected and reading.value is None and reading.field
    assert single_quarter(q2).reason == "missing_cumulative"


def test_precision_is_preserved_until_comparison():
    q1 = replace(sample()[0], revenue=Decimal("1000000"), operating_cost=Decimal("700001"))
    reading = single_quarter(q1)
    assert reading.value == Decimal("0.299999") and reading.value < Decimal("0.30")


def test_linked_revision_retains_old_record_and_percentage_point_change():
    q1, q2, q3 = sample()
    revised = replace(q3, revision="revision2", revision_of="initial", operating_cost=Decimal("205.6"))
    records = build_evidence_records(ProviderResult([q1, q2, q3, revised], "ok"), now=NOW)
    assert records[-2]["value"] == "0.284"
    assert records[-1]["value"] == "0.305"
    assert records[-1]["revision_of"] == records[-2]["source_ref"]
    assert Decimal(records[-1]["change_percentage_points"]) == Decimal("2.1")


def test_revision_of_previous_cumulative_recomputes_dependent_quarter():
    q1, q2, q3 = sample()
    revised = replace(q2, revision="revision2", revision_of="initial",
                      operating_cost=Decimal("135.1"))
    records = build_evidence_records(ProviderResult([q1, q2, q3, revised], "ok"), now=NOW)
    q3_records = [record for record in records if record["period"] == "2026Q3"]
    assert [r["value"] for r in q3_records] == ["0.284", "0.274"]
    assert q3_records[-1]["revision_of"] == q3_records[0]["source_ref"]
    assert q3_records[-1]["source_ref"] != q3_records[0]["source_ref"]


def test_unavailable_provider_does_not_publish_stale_statements():
    assert build_evidence_records(ProviderResult(sample(), "unavailable", "offline"), now=NOW) == []


def test_revision_conflict_propagates_to_a_dependent_quarter():
    q1, q2, q3 = sample()
    revised = replace(q2, revision="unlinked", operating_cost=Decimal("130"))
    records = build_evidence_records(ProviderResult([q1, q2, revised, q3], "ok"), now=NOW)
    assert records[-1]["quality_status"] == "revision_conflict"
    assert records[-1]["value"] is None


def test_unlinked_revision_and_conflicting_source_are_not_comparable():
    q1, q2, q3 = sample()
    revision = replace(q3, revision="other", operating_cost=Decimal("200"))
    records = build_evidence_records(ProviderResult([q1, q2, q3, revision], "ok"), now=NOW)
    assert records[-1]["quality_status"] == "revision_conflict" and records[-1]["value"] is None
    other = [replace(s, source="other") for s in (q1, q2, q3)]
    other[-1] = replace(other[-1], operating_cost=Decimal("200"))
    records = build_evidence_records(ProviderResult([q1, q2, q3, *other], "ok"), now=NOW)
    assert records[-1]["quality_status"] == "source_conflict" and records[-1]["value"] is None
