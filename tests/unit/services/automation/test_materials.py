from datetime import UTC, datetime

from app.services.automation.materials import (
    FixedSampleAnnouncementProvider,
    FixedSampleMaterialsProvider,
    UnavailableAnnouncementProvider,
    UnavailableMaterialsProvider,
)


def test_fixed_announcement_provider_filters_symbol_and_period():
    provider = FixedSampleAnnouncementProvider([{"symbol": "A", "period": "2024"}])
    assert len(provider.fetch("A", "2024").documents) == 1
    assert provider.fetch("A", "2023").reason == "not_found"


def test_fixed_material_provider_respects_disclosure_boundary():
    provider = FixedSampleMaterialsProvider([{"claims": ["claim"], "disclosed_at": "2024-01-01T00:00:00+00:00"}])
    assert len(provider.search("claim", before=datetime(2024, 1, 1, tzinfo=UTC)).documents) == 1
    assert not provider.search("claim", before=datetime(2023, 12, 31, tzinfo=UTC)).documents


def test_unavailable_providers_explain_missing_source():
    assert UnavailableAnnouncementProvider().fetch("A", "2024").reason == "announcement_source_unavailable"
    assert UnavailableMaterialsProvider().search("claim", before=datetime(2024, 1, 1, tzinfo=UTC)).reason == "materials_source_unavailable"
