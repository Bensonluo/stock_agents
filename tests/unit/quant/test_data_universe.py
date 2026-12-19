"""Index universes: the published members of a CSI index, with Shenwan sectors.

The preset universes hold ten to twelve names, so a cross-sectional strategy
selects nearly every symbol in them. CSI 300, 500 and 1000 publish their
members as one file each and Shenwan publishes the constituents of its 31
level-1 industry indices, a sector map that covers nearly all of their members
(one of the 500 CSI 500 members had no sector on 2026-12-05).

Two things are pinned beyond the happy path. The lists are the latest published
ones, not point-in-time, and the membership says so. And when a source fails
after a copy was stored, the copy is served and marked stale; when nothing was
stored, the members are an error and the sectors are simply absent, because a
load can run without sectors but not without symbols.

Fake sources only: the frames carry the provider's column names, taken from
the module so that this file stays ASCII.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pandas as pd
import pytest

from app.config import get_settings
from app.quant.data import universe as universe_module
from app.quant.data.store import MarketDataStore
from app.quant.data.universe import (
    INDEX_UNIVERSES,
    MAX_ERROR_CHARS,
    MEMBER_CODE_COLUMN,
    MEMBER_DATE_COLUMN,
    MEMBERS_SOURCE,
    MEMBERS_TTL,
    MEMBERSHIP_CAVEAT,
    SECTOR_MEMBER_COLUMN,
    SECTOR_SCHEME,
    SECTORS_KEY,
    SECTORS_TTL,
    SW_LEVEL1_NAMES,
    UniverseMembership,
    list_date,
    members_key,
    resolve_index_membership,
)
from app.tools.data.provider_health import provider_health_snapshot, reset_provider_health

_NOW = datetime(2026, 12, 5, 2, 0, tzinfo=UTC)
# Read before the no-pause fixture replaces it for a test.
_RETRY_PAUSE = universe_module.SECTOR_RETRY_PAUSE
_AS_OF = "2026-12-04"
_ALL_INDUSTRIES = list(SW_LEVEL1_NAMES)


class _Clock:
    def __init__(self, now: datetime) -> None:
        self.now = now

    def advance(self, **kwargs) -> None:
        self.now = self.now + timedelta(**kwargs)


class _Sources:
    """Stands in for the CSI constituent files and the Shenwan industry indices."""

    def __init__(
        self, members: dict[str, list[str]], sectors: dict[str, list[str]] | None = None
    ) -> None:
        self.members = members
        self.sectors = sectors or {}
        self.member_calls: list[str] = []
        self.sector_calls: list[str] = []
        self.members_fail = False
        self.members_error: Exception | None = None
        self.sectors_fail: set[str] = set()
        self.sectors_fail_once: set[str] = set()
        self.sectors_asked_twice: set[str] = set()
        self.member_frame = _member_frame

    def fetch_members(self, index_code: str) -> pd.DataFrame:
        self.member_calls.append(index_code)
        if self.members_error is not None:
            raise self.members_error
        if self.members_fail:
            raise ConnectionError("the constituent file could not be downloaded")
        return self.member_frame(self.members[index_code])

    def fetch_sector(self, index_code: str) -> pd.DataFrame:
        self.sector_calls.append(index_code)
        if index_code in self.sectors_fail_once and index_code not in self.sectors_asked_twice:
            self.sectors_asked_twice.add(index_code)
            raise ConnectionError("the industry index did not answer")
        if index_code in self.sectors_fail:
            raise ConnectionError("the industry index did not answer")
        return pd.DataFrame({SECTOR_MEMBER_COLUMN: self.sectors.get(index_code, [])})


def _member_frame(codes: list[str], as_of=_AS_OF) -> pd.DataFrame:
    return pd.DataFrame({MEMBER_DATE_COLUMN: [as_of] * len(codes), MEMBER_CODE_COLUMN: list(codes)})


def _sectors_with(extra: dict[str, list[str]]) -> dict[str, list[str]]:
    """Every industry answers with one placeholder member; ``extra`` adds or replaces."""
    placeholders = {code: [f"00{code[-4:]}"] for code in _ALL_INDUSTRIES}
    return {**placeholders, **extra}


def _resolve(
    sources: _Sources,
    store: MarketDataStore | None,
    clock: _Clock,
    universe_id: str = "cn_csi300_index",
) -> UniverseMembership:
    kwargs = {
        "store": store,
        "fetch_members": sources.fetch_members,
        "fetch_sectors": sources.fetch_sector,
        "now": clock.now,
    }
    return resolve_index_membership(universe_id, **kwargs)


@pytest.fixture(autouse=True)
def _provider_on(monkeypatch: pytest.MonkeyPatch):
    reset_provider_health()
    monkeypatch.setattr(get_settings(), "akshare_enabled", True)
    yield
    reset_provider_health()


@pytest.fixture(autouse=True)
def _no_retry_pause(monkeypatch: pytest.MonkeyPatch):
    """A silent industry's second ask follows at once; one test puts the pause back."""
    monkeypatch.setattr(universe_module, "SECTOR_RETRY_PAUSE", 0)
    yield


def _health(name: str) -> dict:
    return provider_health_snapshot()["providers"].get(name, {})


class TestStaticSpecs:
    def test_three_csi_index_universes(self) -> None:
        order = ["cn_csi1000_index", "cn_csi300_index", "cn_csi500_index"]
        assert sorted(INDEX_UNIVERSES) == order
        assert [INDEX_UNIVERSES[universe_id].index_code for universe_id in order] == [
            "000852",
            "000300",
            "000905",
        ]
        assert {spec.benchmark for spec in INDEX_UNIVERSES.values()} == {"000001.SS"}
        assert {spec.market for spec in INDEX_UNIVERSES.values()} == {"cn"}

    def test_the_industry_table_is_the_shenwan_level_1_scheme(self) -> None:
        assert len(SW_LEVEL1_NAMES) == 31
        assert all(key.startswith("801") and len(key) == 6 for key in SW_LEVEL1_NAMES)
        labels = list(SW_LEVEL1_NAMES.values())
        assert len(set(labels)) == 31
        assert all(label.isascii() for label in labels)
        # Read live from the provider on 2026-12-05.
        assert SW_LEVEL1_NAMES["801780"] == "Banks"
        assert SW_LEVEL1_NAMES["801750"] == "Computers"
        assert SW_LEVEL1_NAMES["801890"] == "Machinery"

    def test_the_caveat_names_survivorship_bias(self) -> None:
        assert "survivorship" in MEMBERSHIP_CAVEAT.lower()
        assert "point-in-time" in MEMBERSHIP_CAVEAT

    def test_each_universe_and_the_sector_map_have_their_own_key(self) -> None:
        assert members_key("cn_csi300_index") == "universe/cn_csi300_index/members"
        assert members_key("cn_csi500_index") != members_key("cn_csi300_index")


class TestListDate:
    def test_it_is_read_from_dates_from_strings_and_absent_when_missing(self) -> None:
        assert list_date(_member_frame(["600036"], as_of=date(2026, 12, 4))) == _AS_OF
        assert list_date(_member_frame(["600036"], as_of="20261204")) == _AS_OF
        assert list_date(pd.DataFrame({MEMBER_CODE_COLUMN: ["600036"]})) is None
        undated = pd.Series([None], dtype=object)
        assert (
            list_date(pd.DataFrame({MEMBER_DATE_COLUMN: undated, MEMBER_CODE_COLUMN: undated[:0]}))
            is None
        )
        restamped = pd.DataFrame(
            {
                MEMBER_DATE_COLUMN: [date(2026, 12, 1), date(2026, 12, 4)],
                MEMBER_CODE_COLUMN: ["600036", "000001"],
            }
        )
        assert list_date(restamped) == _AS_OF  # the latest stamp in the file


class TestResolveMembership:
    @pytest.mark.asyncio
    async def test_members_are_sorted_and_deduplicated_and_their_sectors_labelled(
        self, tmp_path: Path
    ) -> None:
        sources = _Sources(
            {"000300": ["600036", "1", "000001", "600036"]},
            _sectors_with({"801780": ["600036", "000001"]}),
        )

        membership = await _resolve(sources, MarketDataStore(tmp_path / "market.db"), _Clock(_NOW))

        assert isinstance(membership, UniverseMembership)
        assert membership.members == ("000001", "600036")
        assert membership.as_of == _AS_OF
        assert membership.sectors == {"000001": "Banks", "600036": "Banks"}
        assert membership.point_in_time is False
        assert membership.members_stale is False
        assert membership.sectors_stale is False
        # The injected clock, not the wall clock, stamps what is stored.
        assert membership.fetched_at == _NOW
        assert membership.sector_fetched_at == _NOW

    @pytest.mark.asyncio
    async def test_a_copy_is_fresh_up_to_and_including_its_ttl(self, tmp_path: Path) -> None:
        store = MarketDataStore(tmp_path / "market.db")
        clock = _Clock(_NOW)
        sources = _Sources({"000300": ["600036"]}, _sectors_with({}))
        await _resolve(sources, store, clock)

        clock.now += MEMBERS_TTL
        await _resolve(sources, store, clock)
        assert sources.member_calls == ["000300"]

        clock.now += timedelta(seconds=1)
        await _resolve(sources, store, clock)
        assert sources.member_calls == ["000300", "000300"]
        assert len(sources.sector_calls) == 31  # the sector map keeps for a day

    @pytest.mark.asyncio
    async def test_a_stamp_from_a_clock_that_runs_ahead_reports_no_negative_age(
        self, tmp_path: Path
    ) -> None:
        """Another process, whose clock is ahead, may have stored the copy."""
        store = MarketDataStore(tmp_path / "market.db")
        sources = _Sources({"000300": ["600036"]}, _sectors_with({}))
        await _resolve(sources, store, _Clock(_NOW))

        membership = await _resolve(sources, store, _Clock(_NOW - timedelta(hours=1)))

        assert membership.members_stale is False
        assert membership.as_meta()["cache_age_hours"] == 0.0

    @pytest.mark.asyncio
    async def test_an_empty_constituent_file_is_a_failed_download(self, tmp_path: Path) -> None:
        sources = _Sources({"000300": []}, _sectors_with({}))

        with pytest.raises(ValueError, match="cn_csi300_index") as raised:
            await _resolve(sources, MarketDataStore(tmp_path / "market.db"), _Clock(_NOW))

        assert "lists no member" in str(raised.value)
        assert _health("csindex-members")["fail"] == 1

    @pytest.mark.asyncio
    async def test_the_error_a_caller_reads_is_one_bounded_line(self, tmp_path: Path) -> None:
        """It ends in an API response: what the source said, shortened, on one line."""
        sources = _Sources({"000300": ["600036"]}, _sectors_with({}))
        sources.members_error = ConnectionError("page unreadable\n\n" + "x" * 5000)

        with pytest.raises(ValueError, match="cn_csi300_index") as raised:
            await _resolve(sources, MarketDataStore(tmp_path / "market.db"), _Clock(_NOW))

        assert "page unreadable" in str(raised.value)
        assert "\n" not in str(raised.value)
        detail = (
            str(raised.value).split("could not be loaded (", 1)[1].rsplit(") and no copy", 1)[0]
        )
        assert detail == "page unreadable " + "x" * (MAX_ERROR_CHARS - len("page unreadable "))

        # An exception that says nothing still names itself.
        sources.members_error = OSError()
        with pytest.raises(ValueError, match=r"\(OSError\) and no copy is stored"):
            await _resolve(sources, MarketDataStore(tmp_path / "other.db"), _Clock(_NOW))

    @pytest.mark.asyncio
    async def test_a_stored_map_is_labelled_when_it_is_read(self, tmp_path: Path) -> None:
        """The map is stored as index codes; the English label is looked up on each read."""
        store = MarketDataStore(tmp_path / "market.db")
        await store.put(
            SECTORS_KEY,
            {
                "scheme": SECTOR_SCHEME,
                "answered": 31,
                "total": 31,
                "collisions": 0,
                "sectors": {"600036": "801780", "600000": "801999"},
            },
            now=_NOW,
        )
        sources = _Sources({"000300": ["600036", "600000"]}, _sectors_with({}))

        membership = await _resolve(sources, store, _Clock(_NOW))

        assert membership.sectors == {"600036": "Banks", "600000": "sw_801999"}
        assert membership.sector_source == SECTOR_SCHEME
        assert sources.sector_calls == []

    @pytest.mark.asyncio
    async def test_the_metadata_tells_a_reader_what_the_list_is(self, tmp_path: Path) -> None:
        sources = _Sources(
            {"000300": ["600036", "600519", "000001"]},
            _sectors_with({"801780": ["600036", "000001"]}),
        )

        meta = (
            await _resolve(sources, MarketDataStore(tmp_path / "market.db"), _Clock(_NOW))
        ).as_meta()

        assert meta["universe"] == "cn_csi300_index"
        assert meta["index_code"] == "000300"
        assert meta["source"] == MEMBERS_SOURCE
        assert meta["fetched_at"] == _NOW.isoformat()
        assert meta["sector_fetched_at"] == _NOW.isoformat()
        assert meta["members"] == 3
        assert meta["as_of"] == _AS_OF
        assert meta["point_in_time"] is False
        assert meta["sector_source"] == "shenwan_level1"
        assert meta["sector_coverage"] == pytest.approx(2 / 3)
        assert meta["sector_count"] == 1
        assert meta["sector_collisions"] == 0
        assert meta["members_stale"] is False
        assert meta["sectors_stale"] is False
        assert meta["cache_age_hours"] == pytest.approx(0.0)
        assert meta["caveat"] == MEMBERSHIP_CAVEAT

    @pytest.mark.asyncio
    async def test_within_the_ttl_nothing_is_fetched_again(self, tmp_path: Path) -> None:
        store = MarketDataStore(tmp_path / "market.db")
        clock = _Clock(_NOW)
        sources = _Sources({"000300": ["600036"]}, _sectors_with({}))

        await _resolve(sources, store, clock)
        clock.advance(hours=1)
        await _resolve(sources, store, clock)
        # The sector map serves every index universe.
        sources.members["000905"] = ["000001", "600000"]
        await _resolve(sources, store, clock, universe_id="cn_csi500_index")

        assert sources.member_calls == ["000300", "000905"]
        assert len(sources.sector_calls) == 31
        assert _health("csindex-members")["ok"] == 2
        assert _health("sw-industries")["ok"] == 1

    @pytest.mark.asyncio
    async def test_a_failed_member_download_serves_the_stored_list_and_says_so(
        self, tmp_path: Path
    ) -> None:
        store = MarketDataStore(tmp_path / "market.db")
        clock = _Clock(_NOW)
        sources = _Sources({"000300": ["600036", "600519"]}, _sectors_with({}))
        await _resolve(sources, store, clock)

        clock.advance(hours=MEMBERS_TTL.total_seconds() / 3600 + 1)
        sources.members_fail = True
        membership = await _resolve(sources, store, clock)

        assert membership.members == ("600036", "600519")
        assert membership.members_stale is True
        assert membership.stale_reason == "source failed (ConnectionError)"
        assert membership.as_meta()["stale_reason"] == "source failed (ConnectionError)"
        assert membership.as_meta()["cache_age_hours"] == pytest.approx(7.0)
        assert membership.sectors_stale is False
        health = _health("csindex-members")
        assert (health["ok"], health["fail"], health["fallback"]) == (1, 1, 1)

    @pytest.mark.asyncio
    async def test_a_failed_member_download_with_nothing_stored_is_an_error(
        self, tmp_path: Path
    ) -> None:
        sources = _Sources({"000300": ["600036"]}, _sectors_with({}))
        sources.members_fail = True

        with pytest.raises(ValueError, match="cn_csi300_index") as raised:
            await _resolve(sources, MarketDataStore(tmp_path / "market.db"), _Clock(_NOW))

        assert "000300" in str(raised.value)
        assert sources.sector_calls == []  # no point in mapping sectors nobody will use
        assert _health("csindex-members")["fail"] == 1

    @pytest.mark.asyncio
    async def test_a_file_without_member_codes_is_a_failed_download(self, tmp_path: Path) -> None:
        sources = _Sources({"000300": ["600036"]}, _sectors_with({}))
        sources.member_frame = lambda codes, as_of=_AS_OF: pd.DataFrame({"note": ["empty"]})

        with pytest.raises(ValueError, match="cn_csi300_index") as raised:
            await _resolve(sources, MarketDataStore(tmp_path / "market.db"), _Clock(_NOW))

        assert f"has no {MEMBER_CODE_COLUMN!r} column" in str(raised.value)

    @pytest.mark.asyncio
    async def test_a_failed_sector_download_serves_the_stored_map(self, tmp_path: Path) -> None:
        store = MarketDataStore(tmp_path / "market.db")
        clock = _Clock(_NOW)
        sources = _Sources({"000300": ["600036"]}, _sectors_with({"801780": ["600036"]}))
        await _resolve(sources, store, clock)

        clock.advance(hours=SECTORS_TTL.total_seconds() / 3600 + 1)
        sources.sectors_fail = set(_ALL_INDUSTRIES)
        membership = await _resolve(sources, store, clock)

        assert membership.members_stale is False
        assert membership.sectors == {"600036": "Banks"}
        assert membership.sectors_stale is True
        assert membership.sector_stale_reason == "source failed (LookupError)"
        assert membership.as_meta()["sector_stale_reason"] == "source failed (LookupError)"
        assert membership.as_meta()["stale_reason"] is None
        health = _health("sw-industries")
        assert (health["ok"], health["fail"], health["fallback"]) == (1, 1, 1)

    @pytest.mark.asyncio
    async def test_without_a_stored_map_a_failed_sector_download_leaves_the_load_without_sectors(
        self, tmp_path: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        sources = _Sources({"000300": ["600036"]}, _sectors_with({"801780": ["600036"]}))
        sources.sectors_fail = set(_ALL_INDUSTRIES)

        with caplog.at_level(logging.WARNING, logger="app.quant.data.universe"):
            membership = await _resolve(
                sources, MarketDataStore(tmp_path / "market.db"), _Clock(_NOW)
            )

        assert membership.members == ("600036",)
        assert membership.sectors == {}
        assert membership.sector_source is None
        assert membership.sectors_stale is False
        assert membership.as_meta()["sector_coverage"] is None
        assert _health("sw-industries")["fail"] == 1
        # One line that names the indices, not thirty-one lines.
        assert len(caplog.records) == 1
        assert all(code in caplog.records[0].getMessage() for code in _ALL_INDUSTRIES)

    @pytest.mark.asyncio
    async def test_a_sector_scheme_needs_most_industries_to_answer(
        self, tmp_path: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        """25 of 31 is a scheme with a hole; 24 is not a scheme."""
        clock = _Clock(_NOW)
        sources = _Sources({"000300": ["600036"]}, _sectors_with({"801780": ["600036"]}))
        sources.sectors_fail = set(_ALL_INDUSTRIES[25:])
        store = MarketDataStore(tmp_path / "market.db")

        with caplog.at_level(logging.WARNING, logger="app.quant.data.universe"):
            kept = await _resolve(sources, store, clock)

        assert kept.sectors == {"600036": "Banks"}
        assert kept.sectors_stale is False
        assert kept.as_meta()["industries_answered"] == 25
        assert _health("sw-industries")["fallback"] == 1
        assert _ALL_INDUSTRIES[-1] in caplog.text
        assert _ALL_INDUSTRIES[0] not in caplog.text

        sources.sectors_fail = set(_ALL_INDUSTRIES[24:])
        store = MarketDataStore(tmp_path / "other.db")

        refused = await _resolve(sources, store, clock)

        assert refused.sectors == {}
        assert refused.sector_source is None
        assert _health("sw-industries")["fail"] == 1

    @pytest.mark.asyncio
    async def test_an_industry_that_answers_with_no_member_has_not_answered(
        self, tmp_path: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        """An index that returns an empty frame is a hole in the scheme, like one that fails."""
        sources = _Sources({"000300": ["600036"]}, _sectors_with({"801780": ["600036"]}))
        for index_code in _ALL_INDUSTRIES[25:]:
            sources.sectors[index_code] = []
        clock = _Clock(_NOW)

        with caplog.at_level(logging.WARNING, logger="app.quant.data.universe"):
            kept = await _resolve(sources, MarketDataStore(tmp_path / "market.db"), clock)

        assert kept.as_meta()["industries_answered"] == 25
        # The operator's line names them, so the hole can be looked into.
        assert all(code in caplog.text for code in _ALL_INDUSTRIES[25:])

        sources.sectors[_ALL_INDUSTRIES[24]] = []
        refused = await _resolve(sources, MarketDataStore(tmp_path / "other.db"), clock)

        assert refused.sector_source is None
        assert _health("sw-industries")["fail"] == 1

    @pytest.mark.asyncio
    async def test_a_stock_listed_under_two_industries_keeps_the_first_in_table_order(
        self, tmp_path: Path
    ) -> None:
        sources = _Sources(
            {"000300": ["600000"]}, _sectors_with({"801780": ["600000"], "801080": ["600000"]})
        )

        membership = await _resolve(sources, MarketDataStore(tmp_path / "market.db"), _Clock(_NOW))

        assert membership.sectors == {"600000": "Electronics"}
        assert membership.as_meta()["sector_collisions"] == 1

    @pytest.mark.asyncio
    async def test_the_sector_map_is_shared_by_every_index_universe(self, tmp_path: Path) -> None:
        store = MarketDataStore(tmp_path / "market.db")
        clock = _Clock(_NOW)
        sources = _Sources(
            {"000300": ["600036"], "000905": ["000001"]},
            _sectors_with({"801780": ["600036", "000001"]}),
        )

        first = await _resolve(sources, store, clock)
        sources.sectors_fail = set(_ALL_INDUSTRIES)
        clock.advance(hours=1)
        second = await _resolve(sources, store, clock, universe_id="cn_csi500_index")

        assert second.members == ("000001",)
        assert second.sectors == {"000001": "Banks"}
        assert first.sector_fetched_at == second.sector_fetched_at
        assert len(sources.sector_calls) == 31


class TestProviderSwitch:
    @pytest.mark.asyncio
    async def test_a_disabled_provider_is_never_called_and_records_nothing(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(get_settings(), "akshare_enabled", False)
        sources = _Sources({"000300": ["600036"]}, _sectors_with({}))

        with pytest.raises(ValueError, match="AKSHARE_ENABLED"):
            await _resolve(sources, MarketDataStore(tmp_path / "market.db"), _Clock(_NOW))

        assert sources.member_calls == []
        assert sources.sector_calls == []
        assert provider_health_snapshot()["providers"] == {}

    @pytest.mark.asyncio
    async def test_a_disabled_provider_still_serves_what_was_stored_marked_stale(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        store = MarketDataStore(tmp_path / "market.db")
        clock = _Clock(_NOW)
        sources = _Sources({"000300": ["600036"]}, _sectors_with({"801780": ["600036"]}))
        await _resolve(sources, store, clock)
        before = provider_health_snapshot()["providers"]

        clock.advance(days=3)
        monkeypatch.setattr(get_settings(), "akshare_enabled", False)
        membership = await _resolve(sources, store, clock)

        assert membership.members == ("600036",)
        assert membership.sectors == {"600036": "Banks"}
        assert membership.members_stale is True
        assert membership.sectors_stale is True
        assert membership.stale_reason == "provider disabled"
        assert membership.sector_stale_reason == "provider disabled"
        assert sources.member_calls == ["000300"]
        assert provider_health_snapshot()["providers"] == before

    @pytest.mark.asyncio
    async def test_a_fresh_copy_is_served_the_same_whether_the_provider_is_on_or_off(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        store = MarketDataStore(tmp_path / "market.db")
        sources = _Sources({"000300": ["600036"]}, _sectors_with({}))
        await _resolve(sources, store, _Clock(_NOW))

        monkeypatch.setattr(get_settings(), "akshare_enabled", False)
        membership = await _resolve(sources, store, _Clock(_NOW + timedelta(minutes=5)))

        assert membership.members_stale is False
        assert membership.stale_reason is None

    @pytest.mark.asyncio
    async def test_with_the_provider_off_and_no_stored_map_the_load_has_no_sectors(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        store = MarketDataStore(tmp_path / "market.db")
        clock = _Clock(_NOW)
        sources = _Sources({"000300": ["600036"]}, _sectors_with({"801780": ["600036"]}))
        sources.sectors_fail = set(_ALL_INDUSTRIES)
        await _resolve(sources, store, clock)  # the members were stored, no map was

        clock.advance(days=3)
        monkeypatch.setattr(get_settings(), "akshare_enabled", False)
        membership = await _resolve(sources, store, clock)

        assert membership.members == ("600036",)
        assert membership.members_stale is True
        assert membership.sectors == {}
        assert membership.sector_source is None
        assert membership.sectors_stale is False
        assert membership.sector_stale_reason is None


class TestWithoutAStore:
    @pytest.mark.asyncio
    async def test_everything_is_fetched_each_time(self) -> None:
        sources = _Sources({"000300": ["600036"]}, _sectors_with({}))

        await _resolve(sources, None, _Clock(_NOW))
        await _resolve(sources, None, _Clock(_NOW))

        assert sources.member_calls == ["000300", "000300"]
        assert len(sources.sector_calls) == 62


@pytest.mark.asyncio
async def test_an_unknown_index_universe_names_what_is_available() -> None:
    with pytest.raises(ValueError, match="Unknown index universe") as raised:
        await resolve_index_membership("cn_csi300_leaders", store=None)

    assert "cn_csi1000_index" in str(raised.value)


class TestWhyNoSectorMap:
    """A load that ends without a sector map says what the scheme's download looked like."""

    @pytest.mark.asyncio
    async def test_every_industry_raising_is_stated(self) -> None:
        sources = _Sources({"000300": ["600036"]})
        sources.sectors_fail = set(_ALL_INDUSTRIES)

        membership = await _resolve(sources, None, _Clock(_NOW))

        assert membership.sector_source is None
        reason = (
            "the Shenwan level-1 sector map could not be loaded "
            "(only 0 of 31 industries answered (31 raised, 0 came back empty)) and no copy is stored"
        )
        assert membership.sector_missing_reason == reason
        assert membership.as_meta()["sector_missing_reason"] == reason

    @pytest.mark.asyncio
    async def test_raising_and_empty_are_counted_apart(self) -> None:
        answering = _ALL_INDUSTRIES[:20]
        sources = _Sources(
            {"000300": ["600036"]},
            {code: [f"00{code[-4:]}"] for code in answering},
        )
        sources.sectors_fail = set(_ALL_INDUSTRIES[20:29])

        membership = await _resolve(sources, None, _Clock(_NOW))

        assert membership.sector_missing_reason == (
            "the Shenwan level-1 sector map could not be loaded "
            "(only 20 of 31 industries answered (9 raised, 2 came back empty)) and no copy is stored"
        )

    @pytest.mark.asyncio
    async def test_a_complete_scheme_leaves_the_reason_empty(self, tmp_path: Path) -> None:
        sources = _Sources({"000300": ["600036"]}, _sectors_with({"801780": ["600036"]}))

        membership = await _resolve(sources, MarketDataStore(tmp_path / "market.db"), _Clock(_NOW))

        assert membership.sector_source == SECTOR_SCHEME
        assert membership.sector_missing_reason is None
        assert membership.as_meta()["sector_missing_reason"] is None

    @pytest.mark.asyncio
    async def test_a_stored_map_served_stale_leaves_the_reason_empty(self, tmp_path: Path) -> None:
        store = MarketDataStore(tmp_path / "market.db")
        clock = _Clock(_NOW)
        sources = _Sources({"000300": ["600036"]}, _sectors_with({"801780": ["600036"]}))
        await _resolve(sources, store, clock)
        clock.advance(hours=SECTORS_TTL.total_seconds() / 3600 + 1)
        sources.sectors_fail = set(_ALL_INDUSTRIES)

        membership = await _resolve(sources, store, clock)

        assert membership.sector_missing_reason is None


class TestAskingSilentIndustriesOnceMore:
    """An industry that did not answer is asked one more time; a load loses its sector map only
    when the failures outlast that. Measured 2026-12-19: a download that had answered 5 of 31 and
    3 of 31 earlier answered 31 of 31 two seconds later, so a failure is often gone by the retry."""

    def _transient(self) -> _Sources:
        sources = _Sources({"000300": ["600036"]}, _sectors_with({"801780": ["600036"]}))
        sources.sectors_fail_once = set(_ALL_INDUSTRIES[:26])
        return sources

    @pytest.mark.asyncio
    async def test_a_failure_gone_by_the_second_ask_costs_no_map(self, tmp_path: Path) -> None:
        sources = self._transient()

        membership = await _resolve(sources, MarketDataStore(tmp_path / "market.db"), _Clock(_NOW))

        assert membership.sector_source == SECTOR_SCHEME
        assert membership.industries_answered == 31
        assert membership.sector_missing_reason is None
        asked = {code: sources.sector_calls.count(code) for code in _ALL_INDUSTRIES}
        assert asked[_ALL_INDUSTRIES[0]] == 2
        assert asked[_ALL_INDUSTRIES[30]] == 1

    @pytest.mark.asyncio
    async def test_a_failure_that_stays_is_counted_after_the_second_ask(
        self, tmp_path: Path
    ) -> None:
        sources = self._transient()
        sources.sectors_fail = {_ALL_INDUSTRIES[0]}

        membership = await _resolve(sources, MarketDataStore(tmp_path / "market.db"), _Clock(_NOW))

        assert membership.industries_answered == 30
        assert membership.sector_missing_reason is None
        assert sources.sector_calls.count(_ALL_INDUSTRIES[0]) == 2

    @pytest.mark.asyncio
    async def test_a_map_the_scheme_refuses_is_still_refused(self) -> None:
        sources = _Sources({"000300": ["600036"]})
        sources.sectors_fail = set(_ALL_INDUSTRIES)

        membership = await _resolve(sources, None, _Clock(_NOW))

        assert membership.sector_source is None
        assert membership.sector_missing_reason == (
            "the Shenwan level-1 sector map could not be loaded "
            "(only 0 of 31 industries answered (31 raised, 0 came back empty)) and no copy is stored"
        )
        assert len(sources.sector_calls) == 62

    @pytest.mark.asyncio
    async def test_a_scheme_that_answers_is_not_asked_again(self, tmp_path: Path) -> None:
        sources = _Sources({"000300": ["600036"]}, _sectors_with({"801780": ["600036"]}))

        await _resolve(sources, MarketDataStore(tmp_path / "market.db"), _Clock(_NOW))

        assert len(sources.sector_calls) == 31
        assert len(set(sources.sector_calls)) == 31

    @pytest.mark.asyncio
    async def test_the_second_ask_waits_first(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        sleeps: list[float] = []
        real_sleep = asyncio.sleep

        async def spy(seconds: float) -> None:
            sleeps.append(seconds)
            await real_sleep(0)

        monkeypatch.setattr(universe_module, "SECTOR_RETRY_PAUSE", 2.5)
        monkeypatch.setattr(universe_module.asyncio, "sleep", spy)

        await _resolve(self._transient(), MarketDataStore(tmp_path / "market.db"), _Clock(_NOW))

        assert sleeps == [2.5]

    @pytest.mark.asyncio
    async def test_the_pause_is_a_pause_and_not_a_wait(self) -> None:
        assert 0 < _RETRY_PAUSE <= 5

    def test_the_log_names_a_bounded_number_of_kinds(self) -> None:
        whys = ["TimeoutError"] * 3 + ["ConnectionError"] * 5 + ["empty"] * 2 + ["KeyError"] * 1

        assert universe_module._count_by_why(whys) == (
            "ConnectionError x5, TimeoutError x3, empty x2"
        )
        assert universe_module._count_by_why(["empty", "empty"]) == "empty x2"
        assert universe_module._count_by_why([]) == ""

    @pytest.mark.asyncio
    async def test_the_log_names_what_the_silent_industries_did(
        self, tmp_path: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        sources = self._transient()
        sources.sectors_fail = {_ALL_INDUSTRIES[0]}
        with caplog.at_level(logging.WARNING, logger="app.quant.data.universe"):
            await _resolve(sources, MarketDataStore(tmp_path / "market.db"), _Clock(_NOW))

        still_silent = [
            record for record in caplog.records if "after one more ask" in record.message
        ]
        assert len(still_silent) == 1
        assert "1 still silent (ConnectionError x1)" in still_silent[0].message
