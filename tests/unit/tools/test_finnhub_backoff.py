"""Finnhub at the provider back-off: its choke point and every way in.

Finnhub answers a rate limit with HTTP 429, and the choke point swallowed it
as a plain miss: the counters showed a feed that returned nothing, call after
call, and a wide load paid the failed request for every name.

The choke point now reports what an attempt came to, and a held leg is left
out wherever a caller enters it — the snapshot chain, the history chain, the
news feed, the recommendation seam — the way a switched-off provider is:
nothing is asked, nothing is recorded, and the skip is counted on the leg.
That makes two looks at the back-off for one attempt: the entry's, where the
attempt starts, and the choke point's, where the request is made. The entry
asks with the default and so may start the one probe a pause lets through;
the choke point asks with ``probe=False`` and follows it. Each way in is
pinned to come back after a pause.
"""

from __future__ import annotations

import pytest
import requests

import app.tools.data.consensus as consensus
import app.tools.data.fetcher as fetcher
import app.tools.data.fetcher_finnhub as finnhub
from app.config import get_settings
from app.tools.data.provider_backoff import provider_backoff_snapshot
from tests.unit.tools.backoff_support import Clock, use_clock
from tests.unit.tools.keyed_provider_support import (
    CANDLE,
    FINNHUB_KEY,
    FINNHUB_LEG,
    NEWS,
    RECOMMENDATIONS,
    SNAPSHOT_ANSWERS,
    Http,
    Response,
    health,
    must_not_run,
    no_price,
    pause,
    pause_is_over,
    row,
    snapshot_chain,
    us_history_chain,
)

pytestmark = pytest.mark.usefixtures("keyed_providers")


class TestFinnhubChokePoint:
    """What one Finnhub request tells the provider back-off."""

    def test_three_rate_limited_answers_pause_the_leg_and_a_fourth_is_not_asked(self, monkeypatch):
        http = Http(finnhub._FINNHUB_BASE, Response(429, {}))
        monkeypatch.setattr(requests, "get", http)

        for _ in range(3):
            assert finnhub._finnhub_get("/quote", {"symbol": "AAPL"}) is None

        assert row(FINNHUB_LEG)["state"] == "paused"
        assert finnhub._finnhub_get("/quote", {"symbol": "AAPL"}) is None
        assert http.calls == 3
        assert row(FINNHUB_LEG)["skipped"] == 1

    def test_a_good_answer_starts_the_count_again(self, monkeypatch):
        http = Http(
            finnhub._FINNHUB_BASE,
            Response(429, {}),
            Response(429, {}),
            Response(200, {"c": 1.0}),
            Response(429, {}),
            Response(429, {}),
        )
        monkeypatch.setattr(requests, "get", http)

        assert finnhub._finnhub_get("/quote", {"symbol": "AAPL"}) is None
        assert finnhub._finnhub_get("/quote", {"symbol": "AAPL"}) is None
        assert finnhub._finnhub_get("/quote", {"symbol": "AAPL"}) == {"c": 1.0}
        assert finnhub._finnhub_get("/quote", {"symbol": "AAPL"}) is None
        assert finnhub._finnhub_get("/quote", {"symbol": "AAPL"}) is None
        assert provider_backoff_snapshot() == {}  # two answers since the good one

        assert finnhub._finnhub_get("/quote", {"symbol": "AAPL"}) is None

        assert row(FINNHUB_LEG)["state"] == "paused"

    def test_an_empty_object_is_an_answer_about_the_request(self, monkeypatch):
        """It is a miss that is reported: the run of provider failures starts
        again after it, so the rate limit that follows is the first of a new
        run and does not pause the leg."""
        http = Http(
            finnhub._FINNHUB_BASE,
            Response(429, {}),
            Response(429, {}),
            Response(200, {}),
            Response(429, {}),
        )
        monkeypatch.setattr(requests, "get", http)

        for _ in range(4):
            assert finnhub._finnhub_get("/stock/metric", {"symbol": "AAPL"}) is None

        assert http.calls == 4
        assert provider_backoff_snapshot() == {}  # one provider failure since that answer

    def test_a_list_is_served_as_it_is(self, monkeypatch):
        http = Http(finnhub._FINNHUB_BASE, Response(200, []), Response(200, NEWS))
        monkeypatch.setattr(requests, "get", http)

        assert finnhub._finnhub_get("/company-news", {"symbol": "AAPL"}) == []
        assert finnhub._finnhub_get("/company-news", {"symbol": "AAPL"}) == NEWS
        assert provider_backoff_snapshot() == {}

    @pytest.mark.parametrize(
        "answer",
        [requests.ConnectionError("connection dropped"), Response(503, {})],
        ids=["connection", "http-503"],
    )
    def test_a_request_that_dies_counts_for_the_provider(self, monkeypatch, answer):
        http = Http(finnhub._FINNHUB_BASE, answer)
        monkeypatch.setattr(requests, "get", http)

        for _ in range(3):
            assert finnhub._finnhub_get("/quote", {"symbol": "AAPL"}) is None

        assert row(FINNHUB_LEG)["state"] == "paused"
        assert http.calls == 3

    def test_a_rejected_request_is_about_the_request(self, monkeypatch):
        http = Http(finnhub._FINNHUB_BASE, Response(403, {}))
        monkeypatch.setattr(requests, "get", http)

        for _ in range(5):
            assert finnhub._finnhub_get("/quote", {"symbol": "AAPL"}) is None

        assert http.calls == 5
        assert provider_backoff_snapshot() == {}

    def test_a_held_leg_is_not_asked(self, monkeypatch):
        pause(FINNHUB_LEG)
        http = Http(finnhub._FINNHUB_BASE, Response(200, {"c": 1.0}))
        monkeypatch.setattr(requests, "get", http)

        assert finnhub._finnhub_get("/quote", {"symbol": "AAPL"}) is None

        assert http.calls == 0
        assert row(FINNHUB_LEG)["skipped"] == 1

    def test_a_request_that_reaches_the_choke_point_alone_does_not_take_the_probe(
        self, monkeypatch
    ):
        """Every caller asks before it comes here, and the probe is that
        caller's. A request that arrives without one is still held."""
        pause_is_over(monkeypatch, FINNHUB_LEG)
        http = Http(finnhub._FINNHUB_BASE, Response(200, {"c": 1.0}))
        monkeypatch.setattr(requests, "get", http)

        assert finnhub._finnhub_get("/quote", {"symbol": "AAPL"}) is None

        assert http.calls == 0
        assert row(FINNHUB_LEG)["state"] == "paused"
        assert row(FINNHUB_LEG)["skipped"] == 1

    @pytest.mark.parametrize(
        "enabled, key", [(False, FINNHUB_KEY), (True, None)], ids=["switched-off", "keyless"]
    )
    def test_switched_off_or_keyless_is_a_no_op(self, monkeypatch, enabled, key):
        monkeypatch.setattr(get_settings(), "finnhub_enabled", enabled)
        monkeypatch.setattr(get_settings(), "finnhub_api_key", key)
        http = Http(finnhub._FINNHUB_BASE, Response(200, {"c": 1.0}))
        monkeypatch.setattr(requests, "get", http)

        assert finnhub._finnhub_get("/quote", {"symbol": "AAPL"}) is None

        assert http.calls == 0
        assert provider_backoff_snapshot() == {}


class TestFinnhubAtItsEntryPoints:
    """A held Finnhub leg is a no-op wherever a caller enters it, and one
    that may answer again is asked."""

    @pytest.mark.asyncio
    async def test_the_snapshot_chain_leaves_a_held_leg_out(self, monkeypatch):
        pause(FINNHUB_LEG)
        sleeps = snapshot_chain(monkeypatch, finnhub=must_not_run)

        result = await fetcher.fetch_stock_data("AAPL")

        assert result["market_data"]["current_price"] == 123.0
        assert "finnhub" not in health()
        assert len(sleeps) == 2  # one after each provider that was asked
        assert row(FINNHUB_LEG)["skipped"] == 1

    @pytest.mark.asyncio
    async def test_rate_limited_snapshots_pause_the_leg_within_one_name(self, monkeypatch):
        """A snapshot makes four requests. Three rate limits are three
        failures in a row, so the leg pauses while the name is still loading;
        the request then out beside them comes home late and changes nothing."""
        snapshot_chain(monkeypatch, finnhub=None)
        http = Http(finnhub._FINNHUB_BASE, Response(429, {}))
        monkeypatch.setattr(requests, "get", http)

        assert (await fetcher.fetch_stock_data("AAPL"))["market_data"]["current_price"] == 123.0

        assert row(FINNHUB_LEG)["state"] == "paused"
        assert 3 <= http.calls <= 4
        assert health()["finnhub"]["fail"] == 1
        asked = http.calls

        assert (await fetcher.fetch_stock_data("MSFT"))["market_data"]["current_price"] == 123.0

        assert http.calls == asked  # the second name asked nothing of Finnhub
        assert health()["finnhub"]["fail"] == 1  # and recorded nothing
        assert row(FINNHUB_LEG)["skipped"] == 5 - asked

    @pytest.mark.asyncio
    async def test_after_the_pause_a_served_snapshot_reopens_the_leg(self, monkeypatch):
        """The four requests of one snapshot ride the probe the chain let through."""
        snapshot_chain(monkeypatch, finnhub=None)
        pause_is_over(monkeypatch, FINNHUB_LEG)
        http = Http(finnhub._FINNHUB_BASE, by_path=SNAPSHOT_ANSWERS)
        monkeypatch.setattr(requests, "get", http)

        result = await fetcher.fetch_stock_data("AAPL")

        assert result["market_data"]["current_price"] == 234.5
        assert http.calls == 4
        assert health()["finnhub"]["ok"] == 1
        assert provider_backoff_snapshot() == {}

    @pytest.mark.asyncio
    async def test_a_rate_limit_on_the_probe_keeps_the_requests_behind_it(self, monkeypatch):
        """The first request of the snapshot is answered with a 429, and the
        leg pauses again at once. The news request runs beside the first three
        and may be out already; the two behind the quote never are."""
        snapshot_chain(monkeypatch, finnhub=None)
        pause_is_over(monkeypatch, FINNHUB_LEG)
        http = Http(finnhub._FINNHUB_BASE, Response(429, {}))
        monkeypatch.setattr(requests, "get", http)

        result = await fetcher.fetch_stock_data("AAPL")

        assert result["market_data"]["current_price"] == 123.0  # akshare served
        assert 1 <= http.calls <= 2
        assert http.calls + row(FINNHUB_LEG)["skipped"] == 4
        assert health()["finnhub"]["fail"] == 1
        assert (row(FINNHUB_LEG)["state"], row(FINNHUB_LEG)["cooldown_seconds"]) == (
            "paused",
            600.0,
        )

    @pytest.mark.asyncio
    async def test_the_history_chain_leaves_a_held_leg_out(self, monkeypatch):
        pause(FINNHUB_LEG)
        us_history_chain(monkeypatch, finnhub_keyed=True)
        monkeypatch.setattr(fetcher, "_finnhub_historical", must_not_run)
        monkeypatch.setattr(fetcher, "_alphavantage_historical", no_price)  # keyed, and a miss

        result = await fetcher.fetch_historical("AAPL", "1mo")

        assert result["close"] == [10.0, 11.0]
        assert "finnhub-hist" not in health()
        assert row(FINNHUB_LEG)["skipped"] == 1

    @pytest.mark.asyncio
    async def test_after_the_pause_a_served_candle_series_reopens_the_leg(self, monkeypatch):
        """The chain lets the one probe through, and the request follows it."""
        us_history_chain(monkeypatch, finnhub_keyed=True)
        pause_is_over(monkeypatch, FINNHUB_LEG)
        http = Http(finnhub._FINNHUB_BASE, by_path={"/stock/candle": Response(200, CANDLE)})
        monkeypatch.setattr(requests, "get", http)

        result = await fetcher.fetch_historical("AAPL", "1mo")

        assert result["close"] == [1.5, 1.6]
        assert http.calls == 1
        assert health()["finnhub-hist"]["ok"] == 1
        assert provider_backoff_snapshot() == {}

    @pytest.mark.asyncio
    async def test_the_news_feed_stays_empty_and_records_nothing(self, monkeypatch):
        pause(FINNHUB_LEG)
        http = Http(finnhub._FINNHUB_BASE, Response(200, NEWS))
        monkeypatch.setattr(requests, "get", http)

        assert await finnhub.fetch_us_news("AAPL") == []

        assert http.calls == 0
        assert "finnhub-news" not in health()
        assert row(FINNHUB_LEG)["skipped"] == 1

    def test_the_recommendation_seam_records_nothing(self, monkeypatch):
        pause(FINNHUB_LEG)
        http = Http(finnhub._FINNHUB_BASE, Response(200, NEWS))
        monkeypatch.setattr(requests, "get", http)

        assert consensus._sync_fetch_us_raw("AAPL") is None

        assert http.calls == 0
        assert "finnhub-recommendation" not in health()
        assert row(FINNHUB_LEG)["skipped"] == 1

    @pytest.mark.asyncio
    async def test_a_rate_limited_news_feed_pauses_the_leg(self, monkeypatch):
        http = Http(finnhub._FINNHUB_BASE, Response(429, {}))
        monkeypatch.setattr(requests, "get", http)

        for _ in range(3):
            assert await finnhub.fetch_us_news("AAPL") == []

        assert row(FINNHUB_LEG)["state"] == "paused"
        assert http.calls == 3
        assert health()["finnhub-news"]["fail"] == 3

        assert await finnhub.fetch_us_news("AAPL") == []

        assert http.calls == 3  # nothing was asked
        assert health()["finnhub-news"]["fail"] == 3  # nothing was recorded

    @pytest.mark.asyncio
    async def test_after_the_pause_a_served_feed_reopens_the_leg(self, monkeypatch):
        clock = Clock()
        use_clock(monkeypatch, clock)
        http = Http(finnhub._FINNHUB_BASE, Response(429, {}))
        monkeypatch.setattr(requests, "get", http)
        for _ in range(3):
            await finnhub.fetch_us_news("AAPL")
        clock.advance(300.0)
        http.answers = [Response(200, NEWS)]

        assert len(await finnhub.fetch_us_news("AAPL")) == 1

        assert provider_backoff_snapshot() == {}
        assert health()["finnhub-news"]["ok"] == 1

    def test_after_the_pause_a_served_recommendation_feed_reopens_the_leg(self, monkeypatch):
        """The seam asks first, so the probe is its own."""
        pause_is_over(monkeypatch, FINNHUB_LEG)
        http = Http(finnhub._FINNHUB_BASE, Response(200, RECOMMENDATIONS))
        monkeypatch.setattr(requests, "get", http)

        assert consensus._sync_fetch_us_raw("AAPL") == RECOMMENDATIONS

        assert http.calls == 1
        assert health()["finnhub-recommendation"]["ok"] == 1
        assert provider_backoff_snapshot() == {}
