"""Offline material provider contracts for research automation."""

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol


@dataclass(frozen=True)
class ProviderResult:
    documents: list[dict[str, Any]]
    status: str
    reason: str | None = None


class AnnouncementProvider(Protocol):
    def fetch(self, symbol: str, period: str) -> ProviderResult: ...


class MaterialsProvider(Protocol):
    def search(self, query: str, *, before: datetime) -> ProviderResult: ...


class FixedSampleAnnouncementProvider:
    def __init__(self, documents: list[dict[str, Any]]):
        self.documents = documents

    def fetch(self, symbol: str, period: str) -> ProviderResult:
        found = [
            d for d in self.documents if d.get("symbol") == symbol and d.get("period") == period
        ]
        return ProviderResult(
            found, "available" if found else "unavailable", None if found else "not_found"
        )


class FixedSampleMaterialsProvider:
    def __init__(self, documents: list[dict[str, Any]]):
        self.documents = documents

    def search(self, query: str, *, before: datetime) -> ProviderResult:
        found = []
        missing_time = False
        for document in self.documents:
            if query not in document.get("claims", []):
                continue
            try:
                disclosed = datetime.fromisoformat(document["disclosed_at"].replace("Z", "+00:00"))
                if disclosed <= before:
                    found.append(document)
            except (KeyError, ValueError, TypeError, AttributeError):
                missing_time = True
        reason = "disclosure_time_unavailable" if missing_time else None if found else "not_found"
        return ProviderResult(found, "available" if found else "unavailable", reason)


class UnavailableAnnouncementProvider:
    def fetch(self, symbol: str, period: str) -> ProviderResult:
        return ProviderResult([], "unavailable", "announcement_source_unavailable")


class UnavailableMaterialsProvider:
    def search(self, query: str, *, before: datetime) -> ProviderResult:
        return ProviderResult([], "unavailable", "materials_source_unavailable")
