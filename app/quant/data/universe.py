"""Index universes: the published members of a CSI index, with Shenwan sectors.

The preset universes hold ten to twelve names, so a cross-sectional strategy
selects nearly every symbol in them and its IC statistics rest on a handful of
points. CSI 300, CSI 500 and CSI 1000 publish their members as one file each,
and Shenwan publishes the constituents of its 31 level-1 industry indices,
which gave a sector to 1799 of their 1800 members on 2026-12-05 (26 of the 31
industries appear in the CSI 300, 30 in the CSI 500 and all 31 in the CSI
1000). This module loads both, keeps them in the market data store and
resolves one index universe to its members and their sectors.

Both lists are the latest published ones, not point-in-time: a stock that
joined the index last month is treated as a member two years ago, which
flatters the backtest of a momentum or size factor. Every membership says so
(``point_in_time`` and ``MEMBERSHIP_CAVEAT``).

When a source fails after a copy was stored, the copy is served and marked
stale. When nothing was stored, the members are an error (a load cannot run
without symbols) and the sectors are simply absent (a load can run without
sectors).
"""

from __future__ import annotations

import asyncio
import logging
import math
from collections import Counter
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import pandas as pd

from app.config import get_settings
from app.quant.data.panel import MarketKind
from app.quant.data.store import MarketDataStore
from app.tools.data.provider_health import record_provider_outcome

logger = logging.getLogger(__name__)

# The providers' own column names (external API keys).
MEMBER_DATE_COLUMN = "日期"
MEMBER_CODE_COLUMN = "成分券代码"
SECTOR_MEMBER_COLUMN = "证券代码"

CN_INDEX_BENCHMARK = "000001.SS"
MEMBERS_SOURCE = "csindex-cons-file"
MEMBERS_PROVIDER = "csindex-members"
SECTORS_PROVIDER = "sw-industries"
SECTOR_SCHEME = "shenwan_level1"
SECTORS_KEY = "sectors/shenwan_level1"
# Membership is re-read twice a day and the classification once a day; both
# change a few times a year.
MEMBERS_TTL = timedelta(hours=6)
SECTORS_TTL = timedelta(hours=24)
# A sector map is stored only when most of the scheme answered. A map built
# from the few indices that are up is not a classification.
SCHEME_COMPLETION = 0.8
# An industry that did not answer is asked once more after this pause. Short: a load waits on it,
# once a day, and only when something stayed silent.
SECTOR_RETRY_PAUSE = 2.0
# The log of a failed download names this many kinds of failure.
MAX_NAMED_KINDS = 3
# The providers publish the latest lists only. Every membership, and every
# description of one, says so through this flag and the caveat below it.
MEMBERSHIP_POINT_IN_TIME = False

MEMBERSHIP_CAVEAT = (
    "Latest published index membership and industry classification, not point-in-time: "
    "stocks that joined the index later are treated as members throughout, which "
    "flatters backtests (survivorship bias)."
)

# Shenwan level-1 industry indices, 2021 edition, in the provider's own order. The codes and the industries they stand for were read from the
# provider on 2026-12-05. The English names are this module's translations of
# the provider's Chinese names, written for grouping and display; the code is
# the stable identifier.
SW_LEVEL1_NAMES: dict[str, str] = {
    "801010": "Agriculture",
    "801030": "Basic Chemicals",
    "801040": "Steel",
    "801050": "Nonferrous Metals",
    "801080": "Electronics",
    "801110": "Home Appliances",
    "801120": "Food & Beverage",
    "801130": "Textiles & Apparel",
    "801140": "Light Manufacturing",
    "801150": "Pharmaceuticals",
    "801160": "Utilities",
    "801170": "Transportation",
    "801180": "Real Estate",
    "801200": "Commerce & Retail",
    "801210": "Social Services",
    "801230": "Conglomerates",
    "801710": "Building Materials",
    "801720": "Construction",
    "801730": "Power Equipment",
    "801740": "Aerospace & Defense",
    "801750": "Computers",
    "801760": "Media",
    "801770": "Telecom",
    "801780": "Banks",
    "801790": "Non-bank Financials",
    "801880": "Automobiles",
    "801890": "Machinery",
    "801950": "Coal",
    "801960": "Oil & Petrochemicals",
    "801970": "Environmental Protection",
    "801980": "Beauty Care",
}

MemberFetcher = Callable[[str], pd.DataFrame]
SectorFetcher = Callable[[str], pd.DataFrame]


@dataclass(frozen=True)
class IndexUniverseSpec:
    """An index universe: its members are resolved from the provider, not listed."""

    id: str
    name: str
    index_code: str
    description: str
    market: MarketKind = "cn"
    benchmark: str = CN_INDEX_BENCHMARK


INDEX_UNIVERSES: dict[str, IndexUniverseSpec] = {
    "cn_csi300_index": IndexUniverseSpec(
        id="cn_csi300_index",
        name="China A-Share CSI 300 Index Members",
        index_code="000300",
        # Size class as the index provider states it in its factsheet.
        description=(
            "The published members of the CSI 300: large, liquid A-shares, classified into "
            "Shenwan level-1 industries. Membership is the latest published list."
        ),
    ),
    "cn_csi500_index": IndexUniverseSpec(
        id="cn_csi500_index",
        name="China A-Share CSI 500 Index Members",
        index_code="000905",
        description=(
            "The published members of the CSI 500, published by its provider as the CSI "
            "Smallcap 500 Index, classified here into Shenwan level-1 industries. Membership "
            "is the latest published list."
        ),
    ),
    "cn_csi1000_index": IndexUniverseSpec(
        id="cn_csi1000_index",
        name="China A-Share CSI 1000 Index Members",
        index_code="000852",
        description=(
            "The published members of the CSI 1000: small-cap A-shares with good liquidity "
            "outside the CSI 800, classified into Shenwan level-1 industries. Membership is "
            "the latest published list."
        ),
    ),
}


@dataclass(frozen=True)
class UniverseMembership:
    """The members of one index universe and what is known about where they came from."""

    universe_id: str
    index_code: str
    members: tuple[str, ...]
    sectors: dict[str, str]
    as_of: str | None
    fetched_at: datetime
    resolved_at: datetime
    sector_fetched_at: datetime | None = None
    sector_source: str | None = None
    sector_collisions: int = 0
    industries_answered: int | None = None
    members_stale: bool = False
    sectors_stale: bool = False
    stale_reason: str | None = None
    sector_stale_reason: str | None = None
    sector_missing_reason: str | None = None
    point_in_time: bool = MEMBERSHIP_POINT_IN_TIME
    source: str = MEMBERS_SOURCE

    def as_meta(self) -> dict[str, Any]:
        """The membership as plain JSON for the load metadata and the API."""
        with_sector = [symbol for symbol in self.members if symbol in self.sectors]
        return {
            "universe": self.universe_id,
            "index_code": self.index_code,
            "source": self.source,
            "as_of": self.as_of,
            "point_in_time": self.point_in_time,
            "members": len(self.members),
            "fetched_at": self.fetched_at.isoformat(),
            "cache_age_hours": _hours_since(self.fetched_at, self.resolved_at),
            "members_stale": self.members_stale,
            "stale_reason": self.stale_reason,
            "sector_source": self.sector_source,
            "sector_fetched_at": (
                self.sector_fetched_at.isoformat() if self.sector_fetched_at else None
            ),
            "sector_coverage": (
                len(with_sector) / len(self.members)
                if self.sector_source and self.members
                else None
            ),
            "sector_count": len({self.sectors[symbol] for symbol in with_sector}),
            "sector_collisions": self.sector_collisions,
            "industries_answered": self.industries_answered,
            "sectors_stale": self.sectors_stale,
            "sector_stale_reason": self.sector_stale_reason,
            "sector_missing_reason": self.sector_missing_reason,
            "caveat": MEMBERSHIP_CAVEAT,
        }


def members_key(universe_id: str) -> str:
    return f"universe/{universe_id}/members"


def sector_label(index_code: str) -> str:
    """The group label of a Shenwan level-1 industry index."""
    return SW_LEVEL1_NAMES.get(index_code, f"sw_{index_code}")


def list_date(frame: pd.DataFrame) -> str | None:
    """The provider's date stamp of a list, as ISO text, or ``None``."""
    if MEMBER_DATE_COLUMN not in frame.columns:
        return None
    stamps = pd.to_datetime(frame[MEMBER_DATE_COLUMN], errors="coerce").dropna()
    if stamps.empty:
        return None
    return stamps.max().date().isoformat()


def _codes(frame: pd.DataFrame, column: str, what: str) -> list[str]:
    if column not in frame.columns:
        raise LookupError(f"{what} has no {column!r} column")
    return sorted(set(frame[column].astype(str).str.zfill(6)))


def _members_payload(index_code: str, frame: pd.DataFrame) -> dict[str, Any]:
    codes = _codes(frame, MEMBER_CODE_COLUMN, f"the constituent file of index {index_code}")
    if not codes:
        raise LookupError(f"the constituent file of index {index_code} lists no member")
    return {"index_code": index_code, "as_of": list_date(frame), "members": codes}


async def _ask_industry(
    fetch_sectors: SectorFetcher, index_code: str
) -> tuple[list[str], str | None]:
    """The members of one industry index, and ``None``; or no members and what went wrong."""
    try:
        frame = await asyncio.to_thread(fetch_sectors, index_code)
        codes = _codes(frame, SECTOR_MEMBER_COLUMN, f"industry index {index_code}")
    except Exception as exc:  # noqa: BLE001 - one industry must not cost the other thirty
        return [], type(exc).__name__
    if not codes:
        return [], "empty"
    return codes, None


async def _load_sector_map(fetch_sectors: SectorFetcher) -> dict[str, Any]:
    """Symbol to Shenwan level-1 index code, for every industry that answered.

    The indices are read one after another: thirty-one small requests, about a
    second and a half in total, and no reason to press the provider. A stock
    listed under two indices keeps the first in table order. An industry that
    did not answer is asked once more after a short pause, because a failure
    on this endpoint is often gone by then; one that stays silent is left out.
    """
    sectors: dict[str, str] = {}
    collisions = 0
    answered = 0
    raised: list[str] = []
    empty: list[str] = []
    silent: list[tuple[str, str]] = []
    for index_code in SW_LEVEL1_NAMES:
        codes, why = await _ask_industry(fetch_sectors, index_code)
        if why is not None:
            silent.append((index_code, why))
            continue
        answered += 1
        collisions += _add_members(sectors, index_code, codes)
    if silent:
        await asyncio.sleep(SECTOR_RETRY_PAUSE)
        still: list[tuple[str, str]] = []
        for index_code, _ in silent:
            codes, why = await _ask_industry(fetch_sectors, index_code)
            if why is not None:
                still.append((index_code, why))
                continue
            answered += 1
            collisions += _add_members(sectors, index_code, codes)
        silent = still
        raised = [index_code for index_code, why in silent if why != "empty"]
        empty = [index_code for index_code, why in silent if why == "empty"]
        if silent:
            logger.warning(
                "Shenwan industry indices silent after one more ask: %s; %d still silent (%s)",
                ", ".join(index_code for index_code, _ in silent),
                len(silent),
                _count_by_why(why for _, why in silent),
            )
    if answered < math.ceil(SCHEME_COMPLETION * len(SW_LEVEL1_NAMES)):
        # The reason a load ends without a classification is stated for the reader, not only logged.
        raise LookupError(
            f"only {answered} of {len(SW_LEVEL1_NAMES)} industries answered "
            f"({len(raised)} raised, {len(empty)} came back empty)"
        )
    return {
        "scheme": SECTOR_SCHEME,
        "answered": answered,
        "total": len(SW_LEVEL1_NAMES),
        "collisions": collisions,
        "sectors": sectors,
    }


def _add_members(sectors: dict[str, str], index_code: str, codes: list[str]) -> int:
    """Puts each code under its industry; returns how many were already listed under another."""
    collisions = 0
    for code in codes:
        if code in sectors:
            collisions += 1
            continue
        sectors[code] = index_code
    return collisions


def _count_by_why(whys: Iterable[str]) -> str:
    """At most a few kinds of failure with their counts, the most frequent first."""
    counts = Counter(whys)
    listed = sorted(counts, key=lambda kind: (-counts[kind], kind))[:MAX_NAMED_KINDS]
    return ", ".join(f"{kind} x{counts[kind]}" for kind in listed)


def _scheme_detail(payload: dict[str, Any]) -> str | None:
    if payload["answered"] == payload["total"]:
        return None
    return f"{payload['answered']} of {payload['total']} industries answered"


def _fetch_csindex_members(index_code: str) -> pd.DataFrame:
    """The published constituent file of a CSI index: one static download, no V8."""
    import akshare as ak  # lazy: tests inject a source through fetch_members

    return ak.index_stock_cons_csindex(symbol=index_code)


def _fetch_sw_level1(index_code: str) -> pd.DataFrame:
    """The constituents of one Shenwan level-1 industry index (no V8)."""
    import akshare as ak  # lazy: tests inject a source through fetch_sectors

    return ak.index_component_sw(symbol=index_code)


def _hours_since(then: datetime, now: datetime) -> float:
    return round(max(0.0, (now - then).total_seconds()) / 3600, 3)


MAX_ERROR_CHARS = 200


def _describe(exc: Exception) -> str:
    """What a failed source said, on one line and bounded, for the error a caller reads."""
    text = " ".join(str(exc).split())[:MAX_ERROR_CHARS]
    return text or type(exc).__name__


async def _current(
    *,
    store: MarketDataStore | None,
    key: str,
    ttl: timedelta,
    label: str,
    provider: str,
    provider_on: bool,
    now: datetime,
    load: Callable[[], Awaitable[Any]],
    judge: Callable[[Any], str | None] | None = None,
) -> tuple[Any, datetime, bool, str | None]:
    """The stored document within its TTL, else a fresh load, else the stored one marked stale.

    Returns ``(payload, fetched_at, stale, reason)``. Raises ``LookupError``
    when the source was needed, did not deliver and nothing is stored.
    """
    cached = await store.get(key) if store is not None else None
    if cached is not None and now - cached.fetched_at <= ttl:
        return cached.payload, cached.fetched_at, False, None

    def stored_or_raise(reason: str, detail: str) -> tuple[Any, datetime, bool, str | None]:
        if cached is None:
            raise LookupError(f"{label} could not be loaded ({detail}) and no copy is stored")
        return cached.payload, cached.fetched_at, True, reason

    if not provider_on:
        return stored_or_raise("provider disabled", "the data provider is off")
    try:
        payload = await load()
    except Exception as exc:  # noqa: BLE001 - a failed source is one more way to get here
        record_provider_outcome(provider, "fail", str(exc))
        if cached is not None:
            record_provider_outcome(
                provider,
                "fallback",
                f"stored copy from {_hours_since(cached.fetched_at, now):g} hours ago",
            )
        return stored_or_raise(f"source failed ({type(exc).__name__})", _describe(exc))
    if store is not None:
        await store.put(key, payload, now=now)
    degraded = judge(payload) if judge is not None else None
    record_provider_outcome(provider, "ok" if degraded is None else "fallback", degraded)
    return payload, now, False, None


async def resolve_index_membership(
    universe_id: str,
    *,
    store: MarketDataStore | None,
    fetch_members: MemberFetcher | None = None,
    fetch_sectors: SectorFetcher | None = None,
    now: datetime | None = None,
) -> UniverseMembership:
    """Resolve an index universe to its members and their Shenwan level-1 sectors.

    ``store`` keeps both lists between loads; ``None`` reads the sources on
    every call. With ``AKSHARE_ENABLED`` off nothing is requested: a stored
    copy is served, marked stale once past its TTL, and an index whose members
    were never stored is a ``ValueError``.
    """
    spec = INDEX_UNIVERSES.get(universe_id)
    if spec is None:
        raise ValueError(
            f"Unknown index universe {universe_id!r}. Available: {sorted(INDEX_UNIVERSES)}"
        )
    resolved_at = now if now is not None else datetime.now(UTC)
    provider_on = bool(get_settings().akshare_enabled)
    members_fetcher = fetch_members or _fetch_csindex_members

    async def load_members() -> dict[str, Any]:
        frame = await asyncio.to_thread(members_fetcher, spec.index_code)
        return _members_payload(spec.index_code, frame)

    common = {"store": store, "provider_on": provider_on, "now": resolved_at}
    try:
        members, fetched_at, members_stale, stale_reason = await _current(
            key=members_key(universe_id),
            ttl=MEMBERS_TTL,
            label=f"the member list of index universe {universe_id} ({spec.index_code})",
            provider=MEMBERS_PROVIDER,
            load=load_members,
            **common,
        )
    except LookupError as exc:
        hint = "" if provider_on else " Turn AKSHARE_ENABLED on to load it."
        raise ValueError(f"{exc}{hint}") from exc

    sector_fetcher = fetch_sectors or _fetch_sw_level1
    try:
        sector_map, sector_at, sectors_stale, sector_reason = await _current(
            key=SECTORS_KEY,
            ttl=SECTORS_TTL,
            label="the Shenwan level-1 sector map",
            provider=SECTORS_PROVIDER,
            load=lambda: _load_sector_map(sector_fetcher),
            judge=_scheme_detail,
            **common,
        )
        sector_missing_reason = None
    except LookupError as exc:
        sector_map, sector_at, sectors_stale, sector_reason = None, None, False, None
        sector_missing_reason = _describe(exc)

    return _membership(
        spec=spec,
        members=members,
        fetched_at=fetched_at,
        members_stale=members_stale,
        stale_reason=stale_reason,
        sector_map=sector_map,
        sector_at=sector_at,
        sectors_stale=sectors_stale,
        sector_reason=sector_reason,
        sector_missing_reason=sector_missing_reason,
        resolved_at=resolved_at,
    )


def _membership(
    *,
    spec: IndexUniverseSpec,
    members: dict[str, Any],
    fetched_at: datetime,
    members_stale: bool,
    stale_reason: str | None,
    sector_map: dict[str, Any] | None,
    sector_at: datetime | None,
    sectors_stale: bool,
    sector_reason: str | None,
    sector_missing_reason: str | None,
    resolved_at: datetime,
) -> UniverseMembership:
    symbols = tuple(members["members"])
    codes = (sector_map or {}).get("sectors") or {}
    sectors = {symbol: sector_label(codes[symbol]) for symbol in symbols if symbol in codes}
    return UniverseMembership(
        universe_id=spec.id,
        index_code=spec.index_code,
        members=symbols,
        sectors=sectors,
        as_of=members.get("as_of"),
        fetched_at=fetched_at,
        resolved_at=resolved_at,
        sector_fetched_at=sector_at,
        sector_source=SECTOR_SCHEME if sector_map is not None else None,
        sector_collisions=(sector_map or {}).get("collisions", 0),
        industries_answered=(sector_map or {}).get("answered"),
        members_stale=members_stale,
        sectors_stale=sectors_stale,
        stale_reason=stale_reason,
        sector_stale_reason=sector_reason,
        sector_missing_reason=sector_missing_reason,
    )
