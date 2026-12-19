"""Tests for the V2 backtest service methods (data source mocked)."""

from __future__ import annotations

import pandas as pd
import pytest

from app.services.backtest_service import BacktestService


def _ohlc(days: int = 400) -> pd.DataFrame:
    # Dip first, then recover: gives SMA crossovers on a deterministic series.
    decline = [100.0 * (0.998**i) for i in range(days // 3)]
    trough = decline[-1]
    rise = [trough * (1.002**i) for i in range(days - days // 3)]
    closes = decline + rise
    opens = [closes[0]] + closes[:-1]
    index = pd.bdate_range("2024-01-01", periods=days)
    return pd.DataFrame(
        {
            "Open": opens,
            "High": [max(o, c) for o, c in zip(opens, closes)],
            "Low": [min(o, c) for o, c in zip(opens, closes)],
            "Close": closes,
            "Volume": [1_000_000.0] * days,
        },
        index=index,
    )


@pytest.fixture
def service(monkeypatch) -> BacktestService:
    svc = BacktestService()

    async def fake_fetch(symbol: str, start_date: str, end_date: str) -> pd.DataFrame:
        return _ohlc()

    monkeypatch.setattr(svc, "_fetch_data", fake_fetch)
    return svc


class TestRunBacktestV2:
    @pytest.mark.asyncio
    async def test_returns_full_metrics_and_manifest(self, service: BacktestService) -> None:
        result = await service.run_backtest_v2(
            symbol="AAPL",
            strategy="sma_crossover",
            start_date="2024-01-01",
            end_date="2025-12-31",
            strategy_params={"sma_short": 10, "sma_long": 40},
        )

        assert result["symbol"] == "AAPL"
        assert result["params"] == {"sma_short": 10, "sma_long": 40}
        assert "sharpe" in result["metrics"]
        assert result["manifest"]["data_sha256"]
        assert result["manifest"]["bars"] == 400
        assert len(result["equity"]) == 400
        assert result["trades"][0]["action"] == "buy"

    @pytest.mark.asyncio
    async def test_benchmark_produces_excess(self, service: BacktestService) -> None:
        result = await service.run_backtest_v2(
            symbol="AAPL",
            strategy="buy_and_hold",
            start_date="2024-01-01",
            end_date="2025-12-31",
            benchmark_symbol="^GSPC",
        )

        assert result["benchmark_equity"] is not None
        assert result["metrics"]["excess_vs_benchmark"] == pytest.approx(0.0, abs=1e-9)

    @pytest.mark.asyncio
    async def test_legacy_result_states_the_shuffled_return_reading(
        self, service: BacktestService
    ) -> None:
        result = await service.run_backtest(
            symbol="AAPL",
            strategy="buy_and_hold",
            start_date="2024-01-01",
            end_date="2025-12-31",
        )

        reading = result["monte_carlo"]
        assert reading is not None
        assert reading["sims"] == 1000
        assert 0 <= reading["max_drawdown_median"] <= reading["max_drawdown_p95"]
        assert 1 / 1000 <= reading["run_max_drawdown_share"] <= 1.0
        assert result["distribution"]["tail_ratio"] is not None
        assert result["distribution"]["cvar_95_daily"] is not None
        confidence = result["sharpe_confidence"]
        assert confidence["skew"] is not None
        assert confidence["kurtosis"] is not None
        assert confidence["sharpe_band"]["p5"] <= confidence["sharpe_band"]["p95"]
        assert confidence["sharpe_above_zero_prob"] == pytest.approx(0.5, abs=0.5)
        assert confidence["stability"] is not None

    @pytest.mark.asyncio
    async def test_unknown_market_preset_rejected(self, service: BacktestService) -> None:
        with pytest.raises(ValueError, match="Unknown market preset"):
            await service.run_backtest_v2(
                symbol="AAPL",
                strategy="buy_and_hold",
                start_date="2024-01-01",
                end_date="2025-12-31",
                market="moon",
            )


class TestGetStrategyParams:
    """Legacy-endpoint parameter validation against the engine's registry."""

    @pytest.mark.asyncio
    async def test_technical_score_accepts_score_threshold(self, service: BacktestService) -> None:
        # Frontend BacktestForm sends score_threshold; the service used to
        # reject it because a hand-maintained dict omitted technical_score.
        result = await service.run_backtest(
            symbol="AAPL",
            strategy="technical_score",
            start_date="2024-01-01",
            end_date="2025-12-31",
            strategy_params={"score_threshold": 10},
        )
        assert result["strategy"] == "technical_score"
        assert result["final_value"] > 0
        assert len(result["equity"]) == 400

    @pytest.mark.asyncio
    async def test_unknown_parameter_still_rejected(self, service: BacktestService) -> None:
        with pytest.raises(ValueError, match="Unknown strategy parameter"):
            await service.run_backtest(
                symbol="AAPL",
                strategy="sma_crossover",
                start_date="2024-01-01",
                end_date="2025-12-31",
                strategy_params={"no_such_param": 1},
            )

    @pytest.mark.asyncio
    async def test_sma_params_still_accepted(self, service: BacktestService) -> None:
        result = await service.run_backtest(
            symbol="AAPL",
            strategy="sma_crossover",
            start_date="2024-01-01",
            end_date="2025-12-31",
            strategy_params={"sma_short": 10, "sma_long": 40},
        )
        assert result["total_trades"] >= 0
        assert len(result["equity"]) == 400


class TestEventLoopOffload:
    @pytest.mark.asyncio
    async def test_engine_run_keeps_the_loop_responsive(self, monkeypatch) -> None:
        """The CPU-bound engine must run off the event loop: a ticker task
        ticking every 10ms should barely drift while a heavy backtest runs."""
        import asyncio

        service = BacktestService()

        async def big_fetch(symbol: str, start_date: str, end_date: str) -> pd.DataFrame:
            return _ohlc(2500)

        monkeypatch.setattr(service, "_fetch_data", big_fetch)
        loop = asyncio.get_running_loop()
        stop = asyncio.Event()
        lateness: list[float] = []

        async def ticker() -> None:
            next_tick = loop.time()
            while not stop.is_set():
                await asyncio.sleep(max(0.0, next_tick - loop.time()))
                lateness.append(max(0.0, loop.time() - next_tick))
                next_tick += 0.01

        ticker_task = asyncio.create_task(ticker())
        try:
            await asyncio.sleep(0)  # let the ticker reach its first timer
            started = loop.time()
            result = await service.run_backtest_v2(
                symbol="AAPL",
                strategy="sma_crossover",
                start_date="2024-01-01",
                end_date="2025-12-31",
                null_iterations=150,  # ~2s of engine work on 2,500 bars
            )
            elapsed = loop.time() - started
        finally:
            stop.set()
            await ticker_task

        assert result["bars"] == 2500
        # The engine load was real (>= 1.5s of engine work happened).
        assert elapsed >= 1.5
        # A 10ms ticker over `elapsed` must actually tick (ideal ≈ elapsed*100;
        # require half). Pre-fix the inline engine leaves the ticker starved
        # with only the wake-up tick — this gate keeps the harness honest.
        assert len(lateness) >= elapsed * 50
        # Pre-fix the loop stalls whole seconds in ONE gap (measured 1.9s):
        # no single tick may lag its schedule by more than that stall.
        # Residual per-tick jitter (~5-10ms) is GIL sharing with the engine
        # thread — inherent to any in-process thread offload of a pure-Python
        # loop, and bounded by the interpreter's switch interval.
        assert max(lateness) < 0.5


class TestWalkForwardService:
    @pytest.mark.asyncio
    async def test_report_includes_windows_and_manifest(self, service: BacktestService) -> None:
        report = await service.run_walk_forward(
            symbol="AAPL",
            strategy="sma_crossover",
            start_date="2024-01-01",
            end_date="2025-12-31",
            param_grid={"sma_short": [5, 10], "sma_long": [30, 60]},
            train_bars=120,
            test_bars=40,
        )

        assert report["windows"], "expected windows"
        assert report["aggregate"]["windows_run"] == len(report["windows"])
        assert report["manifest"]["configs_tested"] == 4 * len(report["windows"])

    @pytest.mark.asyncio
    async def test_not_enough_data_reported(self, monkeypatch) -> None:
        svc = BacktestService()

        async def tiny_fetch(symbol: str, start_date: str, end_date: str) -> pd.DataFrame:
            return _ohlc(60)

        monkeypatch.setattr(svc, "_fetch_data", tiny_fetch)
        report = await svc.run_walk_forward(
            symbol="AAPL",
            strategy="sma_crossover",
            start_date="2024-01-01",
            end_date="2024-03-31",
            param_grid={"sma_short": [5], "sma_long": [20]},
            train_bars=200,
            test_bars=50,
        )

        assert report["windows"] == []
        assert "error" in report["aggregate"]


class TestCalibrateService:
    @pytest.mark.asyncio
    async def test_calibration_report_with_manifest(self, service: BacktestService) -> None:
        report = await service.calibrate_signals(
            symbol="AAPL",
            strategy="sma_crossover",
            start_date="2024-01-01",
            end_date="2025-12-31",
            horizons=[20],
            strategy_params={"sma_short": 10, "sma_long": 40},
        )

        assert report["strategy"] == "sma_crossover"
        assert "20" in report["by_horizon"]
        assert report["manifest"]["data_sha256"]


class TestProviderChainFallback:
    @pytest.mark.asyncio
    async def test_yfinance_failure_falls_back_to_shared_chain(self, monkeypatch) -> None:

        service = BacktestService()

        class RateLimitedError(Exception):
            pass

        def broken_ticker(symbol: str):
            raise RateLimitedError("Too Many Requests")

        monkeypatch.setattr("app.services.backtest_service.yf.Ticker", broken_ticker)

        async def fake_chain(symbol: str, period: str = "3y") -> dict:
            days = 300
            closes = [100.0 * (1.001**i) for i in range(days)]
            return {
                "dates": [d.isoformat() for d in pd.bdate_range("2024-01-01", periods=days)],
                "open": closes,
                "high": closes,
                "low": closes,
                "close": closes,
                "volume": [1e6] * days,
            }

        monkeypatch.setattr("app.tools.data.fetcher.fetch_historical", fake_chain)

        result = await service.run_backtest(
            symbol="AAPL",
            strategy="buy_and_hold",
            start_date="2024-06-01",
            end_date="2025-06-01",
        )

        assert result["final_value"] > 0
        assert result["total_trades"] >= 1

    @pytest.mark.asyncio
    async def test_chain_exhausted_raises_value_error(self, monkeypatch) -> None:
        service = BacktestService()

        async def empty_chain(symbol: str, period: str = "3y") -> dict:
            return {"dates": [], "close": []}

        monkeypatch.setattr("app.tools.data.fetcher.fetch_historical", empty_chain)

        def broken_ticker(symbol: str):
            raise RuntimeError("rate limited")

        monkeypatch.setattr("app.services.backtest_service.yf.Ticker", broken_ticker)

        with pytest.raises(ValueError, match="No data available"):
            await service._fetch_data("AAPL", "2024-01-01", "2025-01-01")


class TestStooqLastResort:
    @pytest.mark.asyncio
    async def test_chain_ends_at_stooq_csv(self, monkeypatch) -> None:
        """yfinance limited + others down: stooq CSV must rescue the backtest."""

        import app.tools.data.fetcher as fetcher

        days = 300
        closes = [100.0 * (1.001**i) for i in range(days)]
        dates = pd.bdate_range("2024-01-01", periods=days).strftime("%Y-%m-%d")

        class FakeResponse:
            text = "\n".join(
                ["Date,Open,High,Low,Close,Volume"]
                + [f"{d},{c},{c},{c},{c},1000000" for d, c in zip(dates, closes)]
            )

            def raise_for_status(self):
                return None

        monkeypatch.setattr(fetcher.requests, "get", lambda *a, **kw: FakeResponse())

        def broken_ticker(symbol: str):
            raise RuntimeError("Too Many Requests")

        monkeypatch.setattr("app.services.backtest_service.yf.Ticker", broken_ticker)

        # akshare/yahoo-api also fail naturally for a bogus env; force them off
        async def failing(*args, **kwargs):
            raise RuntimeError("down")

        monkeypatch.setattr(fetcher, "_akshare_hist_ok", lambda: False, raising=False)

        service = BacktestService()
        result = await service.run_backtest(
            symbol="AAPL",
            strategy="buy_and_hold",
            start_date="2024-03-01",
            end_date="2025-06-01",
        )
        assert result["final_value"] > 0


class TestDrawdownEpisodes:
    @pytest.mark.asyncio
    async def test_the_v2_response_lists_the_deepest_drawdowns(
        self, service: BacktestService
    ) -> None:
        result = await service.run_backtest_v2(
            symbol="AAPL",
            strategy="buy_and_hold",
            start_date="2024-01-01",
            end_date="2025-12-31",
        )

        episodes = result["drawdown_episodes"]
        assert isinstance(episodes, list) and 1 <= len(episodes) <= 5
        assert episodes[0]["depth"] == pytest.approx(result["metrics"]["max_drawdown"], abs=1e-6)
        # The series dips from its first bar and recovers, so the one episode closes.
        assert episodes[0]["peak_date"] == "2024-01-01"
        assert episodes[0]["recovery_date"] is not None

    @pytest.mark.asyncio
    async def test_the_legacy_response_lists_the_deepest_drawdowns(
        self, service: BacktestService
    ) -> None:
        result = await service.run_backtest(
            symbol="AAPL",
            strategy="buy_and_hold",
            start_date="2024-01-01",
            end_date="2025-12-31",
        )

        episodes = result["drawdown_episodes"]
        assert episodes[0]["depth"] * 100 == pytest.approx(result["max_drawdown"], abs=1e-6)


class TestLegacyRouteKeepsTheDrawdowns:
    @pytest.mark.asyncio
    async def test_the_route_passes_the_drawdowns_through(self, monkeypatch) -> None:
        # The route rebuilds the legacy response through a model; a field the model
        # does not name is dropped there, whatever the service states.
        from fastapi.testclient import TestClient

        from app.main import app

        episode = {
            "peak_date": "2024-06-03",
            "trough_date": "2024-08-23",
            "recovery_date": None,
            "depth": 0.072,
            "bars_to_trough": 58,
            "bars_to_recover": None,
        }

        async def fake_run(self, *args, **kwargs):
            return {
                "final_value": 10_000.0,
                "total_return": 0.0,
                "total_return_pct": 0.0,
                "annual_return": 0.0,
                "sharpe_ratio": 0.0,
                "max_drawdown": 7.2,
                "win_rate": 0.0,
                "total_trades": 2,
                "equity": [{"date": "2024-01-02", "value": 10_000.0}],
                "null_benchmark": None,
                "drawdown_episodes": [episode],
                "trades_list": [{"action": "buy", "date": "2024-07-26 00:00:00", "price": 79.1}],
            }

        monkeypatch.setattr(BacktestService, "run_backtest", fake_run)
        with TestClient(app) as client:
            body = client.post(
                "/api/backtest/run",
                json={
                    "symbol": "AAPL",
                    "strategy": "sma_crossover",
                    "start_date": "2024-01-01",
                    "end_date": "2024-12-31",
                },
            ).json()

        assert body["drawdown_episodes"] == [episode]
        # The fills were always computed and never sent; the page pairs them into trades.
        assert body["trades"] == [{"action": "buy", "date": "2024-07-26 00:00:00", "price": 79.1}]


class TestLegacyBenchmark:
    @pytest.mark.asyncio
    async def test_a_named_benchmark_states_its_return_and_the_run_against_it(
        self, service: BacktestService
    ) -> None:
        result = await service.run_backtest(
            symbol="AAPL",
            strategy="buy_and_hold",
            start_date="2024-01-01",
            end_date="2025-12-31",
            benchmark_symbol="^GSPC",
        )

        benchmark = result["benchmark"]
        assert benchmark["symbol"] == "^GSPC"
        assert benchmark["unavailable"] is False
        # The same bars and the same rule: the run sits on its benchmark.
        assert benchmark["total_return"] == pytest.approx(
            result["total_return_pct"] / 100, abs=1e-6
        )
        assert benchmark["excess"] == pytest.approx(0.0, abs=1e-6)
        assert set(benchmark) == {
            "symbol",
            "unavailable",
            "total_return",
            "excess",
            "beta",
            "alpha_annualized",
            "upside_capture",
            "downside_capture",
            "tracking_error",
            "information_ratio",
            "capture_ratio",
            "batting_average",
            "benchmark_max_drawdown",
            "drawdown_reduction",
            "benchmark_correlation",
            "benchmark_r_squared",
        }
        # Sitting on its benchmark, it fell as far and moved in step with it.
        assert benchmark["drawdown_reduction"] == pytest.approx(0.0, abs=1e-6)
        assert benchmark["benchmark_r_squared"] == pytest.approx(1.0, abs=1e-3)
        # It took the benchmark's gains and losses alike and beat it on no bar.
        assert benchmark["capture_ratio"] == pytest.approx(1.0, rel=1e-3)
        assert benchmark["batting_average"] == pytest.approx(0.0, abs=1e-6)
        # The benchmark's own path, as points on the run's dates, to draw beside the equity.
        curve = result["benchmark_equity"]
        assert [p["date"] for p in curve] == [p["date"] for p in result["equity"]]
        assert curve[0]["value"] == pytest.approx(result["initial_cash"])
        assert curve[-1]["value"] == pytest.approx(
            result["initial_cash"] * (1 + benchmark["total_return"]), rel=1e-5
        )

    @pytest.mark.asyncio
    async def test_a_run_without_a_benchmark_states_none(self, service: BacktestService) -> None:
        result = await service.run_backtest(
            symbol="AAPL",
            strategy="buy_and_hold",
            start_date="2024-01-01",
            end_date="2025-12-31",
        )
        assert result["benchmark"] is None
        assert result["benchmark_equity"] is None

    @pytest.mark.asyncio
    async def test_a_benchmark_without_bars_is_said_so(self, monkeypatch) -> None:
        svc = BacktestService()

        async def fake_fetch(symbol: str, start_date: str, end_date: str) -> pd.DataFrame:
            return _ohlc() if symbol == "AAPL" else pd.DataFrame()

        monkeypatch.setattr(svc, "_fetch_data", fake_fetch)
        result = await svc.run_backtest(
            symbol="AAPL",
            strategy="buy_and_hold",
            start_date="2024-01-01",
            end_date="2025-12-31",
            benchmark_symbol="^GSPC",
        )
        assert result["benchmark"] == {"symbol": "^GSPC", "unavailable": True}
        assert result["total_return_pct"] > 0  # the run itself still answers
        assert result["benchmark_equity"] is None

    @pytest.mark.asyncio
    async def test_a_benchmark_the_fetchers_refuse_is_said_so(self, monkeypatch) -> None:
        # A symbol no source serves comes back as a raised error, not an empty frame.
        svc = BacktestService()

        async def refuse(symbol, start, end):
            if symbol == "^GSPC":
                raise ValueError("No data available for ^GSPC")
            return _ohlc()

        monkeypatch.setattr(svc, "_fetch_data", refuse)
        result = await svc.run_backtest(
            symbol="AAPL",
            strategy="buy_and_hold",
            start_date="2024-01-01",
            end_date="2025-12-31",
            benchmark_symbol="^GSPC",
        )
        assert result["benchmark"] == {"symbol": "^GSPC", "unavailable": True}
        assert result["total_return_pct"] > 0


@pytest.mark.asyncio
async def test_legacy_result_states_the_drawdown_readings_of_the_run(
    service: BacktestService,
) -> None:
    result = await service.run_backtest(
        symbol="AAPL",
        strategy="buy_and_hold",
        start_date="2024-01-01",
        end_date="2025-12-31",
    )

    reading = result["drawdown_readings"]
    assert reading["longest_underwater_bars"] > 0
    assert reading["ulcer_index"] > 0
    assert reading["martin_ratio"] == pytest.approx(
        reading["cagr"] / reading["ulcer_index"], abs=1e-5
    )
    assert reading["recovery_factor"] == pytest.approx(
        result["total_return_pct"] / result["max_drawdown"], abs=1e-3
    )
    assert reading["gain_to_pain_ratio"] is not None


@pytest.mark.asyncio
async def test_legacy_result_states_the_omega_curve_with_its_benchmark_when_one_is_named(
    monkeypatch,
) -> None:
    svc = BacktestService()

    async def fake_fetch(symbol: str, start_date: str, end_date: str) -> pd.DataFrame:
        return _ohlc()

    monkeypatch.setattr(svc, "_fetch_data", fake_fetch)
    result = await svc.run_backtest(
        symbol="AAPL",
        strategy="buy_and_hold",
        start_date="2024-01-01",
        end_date="2025-12-31",
        benchmark_symbol="^GSPC",
    )

    curve = result["omega_curve"]
    assert curve["run"][0][0] == 0
    # The same bars serve both symbols, so the benchmark reads what the run reads.
    assert curve["benchmark"] == curve["run"]


@pytest.mark.asyncio
async def test_legacy_result_states_the_rolling_windows_of_the_run(
    service: BacktestService,
) -> None:
    result = await service.run_backtest(
        symbol="AAPL",
        strategy="buy_and_hold",
        start_date="2024-01-01",
        end_date="2025-12-31",
    )

    reading = result["rolling_windows"]
    assert 0 <= reading["rolling_positive_share_63"] <= 1
    quarter = reading["rolling_extremes"]["63"]
    assert quarter["best"] >= quarter["worst"]
    assert quarter["best_end"] is not None


@pytest.mark.asyncio
async def test_legacy_result_states_the_calendar_periods_of_the_run(
    service: BacktestService,
) -> None:
    result = await service.run_backtest(
        symbol="AAPL",
        strategy="buy_and_hold",
        start_date="2024-01-01",
        end_date="2025-12-31",
    )

    extremes = result["period_extremes"]
    assert extremes["M"]["best"] >= extremes["M"]["worst"]
    # No benchmark is named: the engine's curve is the null strategy's and is not served.
    assert result["omega_curve"]["benchmark"] is None
    assert extremes["M"]["benchmark"] is None
    wins = result["win_periods"]
    assert 0 <= wins["M"]["wins"] <= wins["M"]["periods"]
    assert wins["Y"]["periods"] == 1


@pytest.mark.asyncio
async def test_legacy_result_states_the_risk_adjusted_readings_of_the_run(
    service: BacktestService,
) -> None:
    result = await service.run_backtest(
        symbol="AAPL",
        strategy="buy_and_hold",
        start_date="2024-01-01",
        end_date="2025-12-31",
    )

    reading = result["risk_adjusted_readings"]
    assert set(reading) == {
        "autocorr_penalty",
        "smart_sharpe",
        "smart_sortino",
        "omega_ratio",
        "kelly_fraction",
        "common_sense_ratio",
    }
    assert reading["autocorr_penalty"] >= 1
    assert reading["omega_ratio"] > 0
    assert reading["kelly_fraction"] is not None
    assert reading["common_sense_ratio"] > 0
    sharpe = result["sharpe_ratio"]
    assert reading["smart_sharpe"] == pytest.approx(sharpe / reading["autocorr_penalty"], abs=1e-5)


@pytest.mark.asyncio
async def test_legacy_result_states_the_benchmark_rolling_windows_when_one_is_named(
    monkeypatch,
) -> None:
    svc = BacktestService()

    async def fake_fetch(symbol: str, start_date: str, end_date: str) -> pd.DataFrame:
        return _ohlc()

    monkeypatch.setattr(svc, "_fetch_data", fake_fetch)

    result = await svc.run_backtest(
        symbol="AAPL",
        strategy="buy_and_hold",
        start_date="2024-01-01",
        end_date="2025-12-31",
    )
    assert result["benchmark_rolling_windows"] is None

    result = await svc.run_backtest(
        symbol="AAPL",
        strategy="buy_and_hold",
        start_date="2024-01-01",
        end_date="2025-12-31",
        benchmark_symbol="^GSPC",
    )
    read = result["benchmark_rolling_windows"]
    # The same bars serve both symbols, so the benchmark reads what the run reads.
    assert read["rolling_windows_63"] == result["rolling_windows"]["rolling_windows_63"]
    assert 0 <= read["rolling_positive_share_63"] <= 1
