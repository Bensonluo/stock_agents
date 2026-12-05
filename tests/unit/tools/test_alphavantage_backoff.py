"""Alpha Vantage at the provider back-off: its choke point and the chains.

Alpha Vantage answers inside HTTP 200: a spent quota or a rate limit arrives
as a ``Note`` or ``Information`` message, a bad request as an ``Error
Message``. The fetcher cooled down for a minute after any of them, but none
of it reached the provider back-off, and a request that died was reported
nowhere — so an unreachable endpoint cost a wide load its twenty-second
time-out for every name.

The choke point now reports what an attempt came to, and the chains leave a
held leg out the way they leave out a switched-off provider: nothing is
asked, nothing is recorded, and the skip is counted on the leg. That makes
two looks at the back-off for one attempt: the chain's, where the attempt
starts, and the choke point's, where the request is made. The chain asks with
the default and so may start the one probe a pause lets through; the choke
point asks with ``probe=False`` and follows it.
"""

from __future__ import annotations

import pytest
import requests

import app.tools.data.fetcher as fetcher
from app.config import get_settings
from app.tools.data.provider_backoff import provider_backoff_snapshot
from tests.unit.tools.keyed_provider_support import (
    AV_LEG,
    AV_PARAMS,
    BAD_REQUEST,
    QUOTA,
    QUOTE,
    RATE_LIMIT,
    SERIES,
    Http,
    Response,
    ask_alphavantage,
    health,
    must_not_run,
    pause,
    pause_is_over,
    recent_series,
    row,
    snapshot_chain,
    us_history_chain,
)

pytestmark = pytest.mark.usefixtures("keyed_providers")


class TestAlphaVantageChokePoint:
    """What one Alpha Vantage request tells the provider back-off."""

    @pytest.mark.parametrize("message", [QUOTA, RATE_LIMIT], ids=["quota", "rate-limit"])
    def test_three_spent_quota_answers_pause_the_leg(self, monkeypatch, message):
        http = Http(fetcher._ALPHAVANTAGE_BASE, Response(200, message))
        monkeypatch.setattr(requests, "get", http)

        for _ in range(3):
            assert ask_alphavantage(monkeypatch) is None

        assert row(AV_LEG)["state"] == "paused"
        assert ask_alphavantage(monkeypatch) is None
        assert http.calls == 3
        assert row(AV_LEG)["skipped"] == 1

    def test_the_fetchers_minute_cooldown_still_holds_the_leg_back(self, monkeypatch):
        """Inside the minute after a message nothing is asked, so the pause
        takes three minutes of quota answers, not three seconds."""
        http = Http(fetcher._ALPHAVANTAGE_BASE, Response(200, QUOTA))
        monkeypatch.setattr(requests, "get", http)

        for _ in range(3):
            assert fetcher._alphavantage_get(AV_PARAMS) is None

        assert http.calls == 1
        assert provider_backoff_snapshot() == {}

    def test_an_error_message_is_about_the_request(self, monkeypatch):
        http = Http(fetcher._ALPHAVANTAGE_BASE, Response(200, BAD_REQUEST))
        monkeypatch.setattr(requests, "get", http)

        for _ in range(5):
            assert ask_alphavantage(monkeypatch) is None

        assert http.calls == 5
        assert provider_backoff_snapshot() == {}

    def test_an_answer_that_is_no_object_is_about_the_request(self, monkeypatch):
        """It is a miss that is reported: the run of provider failures starts
        again after it, so the quota answer that follows is the first of a
        new run and does not pause the leg."""
        http = Http(
            fetcher._ALPHAVANTAGE_BASE,
            Response(200, QUOTA),
            Response(200, QUOTA),
            Response(200, []),
            Response(200, QUOTA),
        )
        monkeypatch.setattr(requests, "get", http)

        for _ in range(4):
            assert ask_alphavantage(monkeypatch) is None

        assert http.calls == 4
        assert provider_backoff_snapshot() == {}  # one provider failure since that answer

    def test_a_good_answer_is_served_and_starts_the_count_again(self, monkeypatch):
        http = Http(
            fetcher._ALPHAVANTAGE_BASE,
            Response(200, QUOTA),
            Response(200, QUOTA),
            Response(200, SERIES),
            Response(200, QUOTA),
            Response(200, QUOTA),
        )
        monkeypatch.setattr(requests, "get", http)

        assert ask_alphavantage(monkeypatch) is None
        assert ask_alphavantage(monkeypatch) is None
        assert ask_alphavantage(monkeypatch) == SERIES
        assert ask_alphavantage(monkeypatch) is None
        assert ask_alphavantage(monkeypatch) is None
        assert provider_backoff_snapshot() == {}  # two answers since the good one

        assert ask_alphavantage(monkeypatch) is None

        assert row(AV_LEG)["state"] == "paused"

    @pytest.mark.parametrize(
        "answer",
        [
            requests.ConnectionError("connection dropped"),
            requests.exceptions.ReadTimeout("read timed out"),
            Response(500, {}),
        ],
        ids=["connection", "timeout", "http-500"],
    )
    def test_a_request_that_dies_counts_for_the_provider(self, monkeypatch, answer):
        http = Http(fetcher._ALPHAVANTAGE_BASE, answer)
        monkeypatch.setattr(requests, "get", http)

        for _ in range(3):
            assert ask_alphavantage(monkeypatch) is None

        assert row(AV_LEG)["state"] == "paused"
        assert http.calls == 3

    def test_a_rejected_request_is_about_the_request(self, monkeypatch):
        http = Http(fetcher._ALPHAVANTAGE_BASE, Response(400, {}))
        monkeypatch.setattr(requests, "get", http)

        for _ in range(5):
            assert ask_alphavantage(monkeypatch) is None

        assert http.calls == 5
        assert provider_backoff_snapshot() == {}

    def test_a_held_leg_is_not_asked(self, monkeypatch):
        pause(AV_LEG)
        http = Http(fetcher._ALPHAVANTAGE_BASE, Response(200, SERIES))
        monkeypatch.setattr(requests, "get", http)

        assert ask_alphavantage(monkeypatch) is None

        assert http.calls == 0
        assert row(AV_LEG)["skipped"] == 1

    def test_a_request_that_reaches_the_choke_point_alone_does_not_take_the_probe(
        self, monkeypatch
    ):
        """The chains ask before they come here, and the probe is theirs. A
        request that arrives without one is still held, and the leg waits for
        a path that asks first."""
        pause_is_over(monkeypatch, AV_LEG)
        http = Http(fetcher._ALPHAVANTAGE_BASE, Response(200, SERIES))
        monkeypatch.setattr(requests, "get", http)

        assert ask_alphavantage(monkeypatch) is None

        assert http.calls == 0
        assert row(AV_LEG)["state"] == "paused"
        assert row(AV_LEG)["skipped"] == 1

    def test_no_key_is_a_no_op(self, monkeypatch):
        monkeypatch.setattr(get_settings(), "alpha_vantage_key", None)
        http = Http(fetcher._ALPHAVANTAGE_BASE, Response(200, SERIES))
        monkeypatch.setattr(requests, "get", http)

        assert ask_alphavantage(monkeypatch) is None

        assert http.calls == 0
        assert provider_backoff_snapshot() == {}


class TestAlphaVantageInTheChains:
    @pytest.mark.asyncio
    async def test_the_history_chain_leaves_a_held_leg_out(self, monkeypatch):
        pause(AV_LEG)
        us_history_chain(monkeypatch)
        monkeypatch.setattr(fetcher, "_alphavantage_historical", must_not_run)

        result = await fetcher.fetch_historical("AAPL", "1mo")

        assert result["close"] == [10.0, 11.0]
        assert "alphavantage-hist" not in health()
        assert row(AV_LEG)["skipped"] == 1

    @pytest.mark.asyncio
    async def test_the_snapshot_chain_leaves_a_held_leg_out(self, monkeypatch):
        pause(AV_LEG)
        sleeps = snapshot_chain(monkeypatch, alphavantage=must_not_run)

        result = await fetcher.fetch_stock_data("AAPL")

        assert result["market_data"]["current_price"] == 123.0
        assert "alphavantage" not in health()
        assert len(sleeps) == 2  # one after each provider that was asked
        assert row(AV_LEG)["skipped"] == 1

    @pytest.mark.asyncio
    async def test_quota_answers_through_the_history_chain_pause_the_leg(self, monkeypatch):
        us_history_chain(monkeypatch, sina_serves=False)
        http = Http(fetcher._ALPHAVANTAGE_BASE, Response(200, QUOTA))
        monkeypatch.setattr(requests, "get", http)

        for _ in range(3):
            monkeypatch.setattr(fetcher, "_AV_COOLDOWN_UNTIL", 0.0)
            await fetcher.fetch_historical("AAPL", "3mo")

        assert row(AV_LEG)["state"] == "paused"
        assert http.calls == 3
        assert health()["alphavantage-hist"]["fail"] == 3

        answer = await fetcher.fetch_historical("AAPL", "3mo")

        assert answer["error"] == "All providers failed for AAPL"
        assert http.calls == 3  # nothing was asked
        assert health()["alphavantage-hist"]["fail"] == 3  # nothing was recorded
        assert row(AV_LEG)["skipped"] == 1

    @pytest.mark.asyncio
    async def test_after_the_pause_a_served_series_reopens_the_leg(self, monkeypatch):
        """The chain lets the one probe through, and the request follows it."""
        us_history_chain(monkeypatch)
        pause_is_over(monkeypatch, AV_LEG)
        http = Http(fetcher._ALPHAVANTAGE_BASE, Response(200, recent_series()))
        monkeypatch.setattr(requests, "get", http)

        result = await fetcher.fetch_historical("AAPL", "1mo")

        assert len(result["dates"]) >= 30  # Alpha Vantage's series, not Sina's two bars
        assert http.calls == 1
        assert health()["alphavantage-hist"]["ok"] == 1
        assert provider_backoff_snapshot() == {}

    @pytest.mark.asyncio
    async def test_after_the_pause_a_served_quote_reopens_the_leg(self, monkeypatch):
        """The chain lets the one probe through, and the request follows it."""
        snapshot_chain(monkeypatch, alphavantage=None)
        pause_is_over(monkeypatch, AV_LEG)
        http = Http(fetcher._ALPHAVANTAGE_BASE, Response(200, QUOTE))
        monkeypatch.setattr(requests, "get", http)

        result = await fetcher.fetch_stock_data("AAPL")

        assert result["market_data"]["current_price"] == 227.5
        assert http.calls == 1
        assert health()["alphavantage"]["ok"] == 1
        assert provider_backoff_snapshot() == {}

    @pytest.mark.asyncio
    async def test_a_quota_answer_on_the_probe_pauses_the_leg_again(self, monkeypatch):
        """The pause doubles, and the next name is left out as before."""
        us_history_chain(monkeypatch, sina_serves=False)
        pause_is_over(monkeypatch, AV_LEG)
        http = Http(fetcher._ALPHAVANTAGE_BASE, Response(200, QUOTA))
        monkeypatch.setattr(requests, "get", http)

        await fetcher.fetch_historical("AAPL", "3mo")
        await fetcher.fetch_historical("MSFT", "3mo")

        assert http.calls == 1
        assert health()["alphavantage-hist"]["fail"] == 1  # nothing recorded for the second name
        leg = row(AV_LEG)
        assert (leg["state"], leg["cooldown_seconds"], leg["escalations"]) == ("paused", 600.0, 1)
