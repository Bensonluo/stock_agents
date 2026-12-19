"""The legacy route states the trade-distribution readings of a run."""

from app.api.routes.backtest import BacktestResponse

TRADE_STAT_KEYS = (
    "won_trades",
    "lost_trades",
    "profit_factor",
    "avg_trade",
    "avg_win",
    "avg_loss",
    "payoff_ratio",
    "largest_win",
    "largest_loss",
    "avg_bars_held",
    "time_in_market",
    "sqn",
    "sqn_trades",
    "max_win_streak",
    "max_loss_streak",
    "buy_hold_return",
    "excess_vs_buy_hold",
)


def test_the_route_model_names_trade_stats() -> None:
    assert "trade_stats" in BacktestResponse.model_fields


def test_service_states_every_reading_under_trade_stats() -> None:
    from app.services import backtest_service

    assert backtest_service.TRADE_STAT_KEYS == TRADE_STAT_KEYS


def _service_result() -> dict:
    return {
        "symbol": "AAPL",
        "strategy": "buy_and_hold",
        "initial_cash": 10_000.0,
        "final_value": 10_500.0,
        "total_return": 500.0,
        "total_return_pct": 5.0,
        "annual_return": 5.0,
        "sharpe_ratio": 1.0,
        "max_drawdown": 1.0,
        "win_rate": 100.0,
        "total_trades": 1,
        "trade_stats": {key: None for key in TRADE_STAT_KEYS} | {"won_trades": 1},
        "trades_list": [],
        "drawdown_episodes": [],
        "equity": [],
        "null_benchmark": None,
    }


def test_the_route_hands_the_service_trade_stats_to_the_client(monkeypatch) -> None:
    import asyncio

    from app.api.routes import backtest as route

    class Service:
        async def run_backtest(self, **kwargs: object) -> dict:
            return _service_result()

    monkeypatch.setattr(route, "BacktestService", Service)
    response = asyncio.run(
        route.run_backtest(
            route.BacktestRequest(
                symbol="AAPL",
                strategy="buy_and_hold",
                start_date="2024-01-01",
                end_date="2024-06-30",
            )
        )
    )
    assert response.trade_stats["won_trades"] == 1


def test_the_legacy_request_takes_an_optional_benchmark() -> None:
    from pydantic import ValidationError

    from app.api.routes.backtest import BacktestRequest

    def request(**updates: object) -> BacktestRequest:
        fields = {
            "symbol": "AAPL",
            "strategy": "buy_and_hold",
            "start_date": "2024-01-01",
            "end_date": "2024-06-30",
        }
        return BacktestRequest(**{**fields, **updates})

    assert request().benchmark_symbol is None
    assert request(benchmark_symbol=" ^GSPC ").benchmark_symbol == "^GSPC"
    for bad in ("", "   ", "a b"):
        try:
            request(benchmark_symbol=bad)
        except ValidationError:
            continue
        raise AssertionError(f"benchmark_symbol {bad!r} should be refused")


def test_the_route_passes_a_named_benchmark_both_ways(monkeypatch) -> None:
    import asyncio

    from app.api.routes import backtest as route

    seen: dict[str, object] = {}

    class Service:
        async def run_backtest(self, **kwargs: object) -> dict:
            seen.update(kwargs)
            return {**_service_result(), "benchmark": {"symbol": kwargs["benchmark_symbol"]}}

    monkeypatch.setattr(route, "BacktestService", Service)
    response = asyncio.run(
        route.run_backtest(
            route.BacktestRequest(
                symbol="AAPL",
                strategy="buy_and_hold",
                start_date="2024-01-01",
                end_date="2024-06-30",
                benchmark_symbol="^GSPC",
            )
        )
    )
    assert seen["benchmark_symbol"] == "^GSPC"
    assert response.benchmark == {"symbol": "^GSPC"}
