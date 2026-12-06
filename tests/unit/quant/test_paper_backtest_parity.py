"""One rule set for the paper desk and the backtest engine.

``plan_rebalance`` writes a paper account's orders and ``run_portfolio_backtest``
simulates a book. Both read the order rules from ``trade_rules.py``, and the
engine takes the two rules a paper account trades under that a backtest request
could not ask for before: ``min_trade_notional`` and ``cash_buffer_pct``. The
tests here hand both paths the same book, prices, targets and rules, and hold
them to the same orders.

What the books leave out on purpose, because the two paths settle it differently:

- Cash a buy is short of. The engine cuts the buy down to what cash covers; the
  desk rejects the whole order. ``TestStatedDifferences`` states both.
- The liquidity cap. The engine cuts a buy down to it; the desk's gate rejects
  the whole order. No liquidity is passed on either path here.
- Suspension and a locked price limit, which exist only in the engine.
- Costs. The desk books each fill at amounts rounded to four decimals, and the
  engine keeps full precision, so the equity the two read drifts apart by less
  than 0.0001 per fill. That is enough to move a target notional that sits on a
  lot boundary. Every test runs both paths without costs but the last one, which
  runs the desk's own cost model.

The desk's gate keeps its own rules — a price collar, single-order and
single-weight caps, a turnover cap — and the books here stay inside them: every
test reads what the desk rejected.

The capital fit (``capital_fit.py``) is read by both paths too: a backtest does
not fit unless asked for, and the paper desk fits unless turned off.
``TestTheFitOnBothPaths`` hands the two the same rule set with it on, and
``TestStatedDifferences`` states what the desk's own default comes to.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from app.backtest.costs import CN_STOCK, ZERO, CostModel
from app.quant.backtest.engine import PortfolioBacktestConfig
from app.quant.data.panel import MarketPanel
from app.quant.execution.broker import PaperBroker
from app.quant.execution.ledger import PaperOMS, QuantLedger
from app.quant.execution.rebalancer import RebalanceConfig
from app.quant.execution.risk_gate import PreTradeRiskGate, PreTradeRiskLimits
from app.quant.portfolio.capital_fit import DEFAULT_MAX_WEIGHT
from tests.unit.quant.trade_rules_support import LOT, blocked, flat_cn_panel, run_schedule, slate

ACCOUNT = "parity"

# Prices in CNY, flat over four bars; the two names with a list run along it.
PRICES: dict[str, float | list[float]] = {
    "600000": 2.0,
    "600036": 3.5,
    "000858": 12.0,
    "300750": 20.0,
    "002594": 33.0,
    "601899": 1.5,
    "000001": 4.0,
    "600941": 2.5,
    "600519": 9.0,
    "601318": 45.0,
    # A lot is worth 500 at 5.0. The name then falls 9.4 %, inside the gate's
    # price collar, and its exit is worth 453.
    "600276": [5.0, 5.0, 4.53, 4.53],
    # 300 shares are bought at 2.0. At 1.9 the trim the second target asks for
    # is worth 190.
    "600900": [2.0, 2.0, 1.9, 1.9],
}

# The first target names ten names and weighs 0.793 of the equity. A lot of
# 002594 costs 3,300, more than the 250 it is asked for.
STEP_ONE = {
    "600000": 0.19,
    "600036": 0.19,
    "000858": 0.17,
    "300750": 0.03,
    "002594": 0.0025,
    "600276": 0.006,
    "600900": 0.006,
    "601899": 0.19,
    "000001": 0.0045,
    "600941": 0.004,
}
# 000858 and 600276 leave, 600519 and 601318 enter, and the two names the first
# target left under the minimum are asked for again. Gross 0.7737.
STEP_TWO = {
    "600000": 0.19,
    "600036": 0.186,
    "000858": 0.0,
    "300750": 0.03,
    "002594": 0.0025,
    "601318": 0.15,
    "600276": 0.0,
    "600900": 0.0044,
    "601899": 0.0084,
    "000001": 0.0084,
    "600941": 0.004,
    "600519": 0.19,
}
# A book of six names that asks for 0.995 of the equity.
STEP_THREE = {
    "600000": 0.17,
    "600036": 0.17,
    "300750": 0.17,
    "601318": 0.165,
    "600519": 0.16,
    "000858": 0.16,
}
# A target signalled on bar ``t`` trades at bar ``t + 1``'s open: bars 1, 2 and 3.
SCHEDULE = {0: STEP_ONE, 1: STEP_TWO, 2: STEP_THREE}

DEADBANDS = (0.0, 0.005, 0.01)
MINIMUMS = (0.0, 500.0)
BUFFERS = (0.0, 0.01)
CAPITALS = (100_000.0, 1_000_000.0)

# The orders of the three rebalances at 100,000 under no deadband, no cash buffer
# and a minimum of 500, worked out by hand.
HAND_COMPUTED = [
    # 000001 is asked for 100 shares, worth 400, and 600941 for 100, worth 250.
    [
        ("000858", "buy", 1400),
        ("300750", "buy", 100),
        ("600000", "buy", 9500),
        ("600036", "buy", 5400),
        ("600276", "buy", 100),
        ("600900", "buy", 300),
        ("601899", "buy", 12600),
    ],
    # The book is worth 99,923: 600276 has fallen to 4.53 and 600900 to 1.9. The
    # minimum lays aside four orders. Three are trims of 100 shares, on 600000,
    # 600036 and 600900, worth 200, 350 and 190; the fourth is the 100 shares of
    # 600941 it asks for, worth 250.
    [
        ("000001", "buy", 200),
        ("000858", "sell", 1400),
        ("600276", "sell", 100),
        ("600519", "buy", 2100),
        ("601318", "buy", 300),
        ("601899", "sell", 12100),
    ],
    # The book is worth 99,353.
    [
        ("000001", "sell", 200),
        ("000858", "buy", 1300),
        ("300750", "buy", 700),
        ("600000", "sell", 1100),
        ("600036", "sell", 600),
        ("600519", "sell", 400),
        ("600900", "sell", 300),
        ("601899", "sell", 500),
    ],
]
# What the minimum held back over the three rebalances. The engine has always
# recorded these; the desk now records the same six orders on its plan.
HELD_BY_MINIMUM = [
    ("000001", "buy", 100, "min_trade_notional"),
    ("600000", "sell", 100, "min_trade_notional"),
    ("600036", "sell", 100, "min_trade_notional"),
    ("600900", "sell", 100, "min_trade_notional"),
    ("600941", "buy", 100, "min_trade_notional"),
    ("600941", "buy", 100, "min_trade_notional"),
]
# The first slate at 100,000 under the paper account's rules with the capital fit
# on, worked out by hand. Three names are passed over — 002594, 000001 and 600941,
# which a lot of the 0.793 gross has no room for once the others are kept — and
# the seven kept are scaled up by 0.793 / 0.782, which hands the three largest one
# more lot each.
FITTED_BY_HAND = [
    ("000858", "buy", 1400),
    ("300750", "buy", 100),
    ("600000", "buy", 9600),
    ("600036", "buy", 5500),
    ("600276", "buy", 100),
    ("600900", "buy", 300),
    ("601899", "buy", 12800),
]

Slate = list[tuple[str, str, int]]
Rejections = list[tuple[str, tuple[str, ...]]]


def _four_bars() -> dict[str, list[float]]:
    return {
        symbol: [price] * 4 if isinstance(price, float) else price
        for symbol, price in PRICES.items()
    }


PANEL = flat_cn_panel(_four_bars())


def paper_slates(
    path: Path,
    cash: float,
    *,
    config: RebalanceConfig | None = None,
    limits: PreTradeRiskLimits | None = None,
    panel: MarketPanel = PANEL,
    schedule: dict[int, dict[str, float]] = SCHEDULE,
    cost_model: CostModel = ZERO,
) -> tuple[list[Slate], list[Rejections], list[tuple[str, str, int, str]]]:
    """Run the desk on ``schedule``: its fills, what it rejected and what it held back.

    ``config=None`` and ``limits=None`` leave the desk on its own defaults. The
    held-back rows are ``(symbol, side, shares, reason)``, the shape the engine
    records its own in.
    """
    path.mkdir(parents=True, exist_ok=True)
    ledger = QuantLedger(db_path=path / "parity.db")
    ledger.create_account(ACCOUNT, "Parity", initial_cash=cash, market="cn")
    oms = PaperOMS(
        ledger=ledger,
        broker=PaperBroker(cost_model=cost_model),
        risk_gate=PreTradeRiskGate() if limits is None else PreTradeRiskGate(limits),
        rebalance_config=config,
    )

    slates: list[Slate] = []
    rejections: list[Rejections] = []
    held_back: list[tuple[str, str, int, str]] = []
    for step, signal_bar in enumerate(sorted(schedule)):
        execution_bar = signal_bar + 1
        prices = {symbol: float(panel.open.iloc[execution_bar][symbol]) for symbol in panel.symbols}
        report = oms.rebalance_to_weights(
            ACCOUNT,
            schedule[signal_bar],
            prices,
            rebalance_id=f"step-{step}",
            as_of=panel.dates[execution_bar].strftime("%Y-%m-%d"),
        )
        slates.append(sorted((fill.symbol, fill.side, int(fill.shares)) for fill in report.fills))
        rejections.append(
            sorted((check.order.symbol, check.violations) for check in report.rejected)
        )
        held_back.extend(
            (row.symbol, row.side, int(row.shares), row.reason) for row in report.blocked_orders
        )
    return slates, rejections, sorted(held_back)


def desk_held_back(
    path: Path,
    cash: float,
    *,
    deadband: float = 0.0,
    minimum: float = 0.0,
    buffer: float = 0.0,
    panel: MarketPanel = PANEL,
    schedule: dict[int, dict[str, float]] = SCHEDULE,
) -> list[tuple[str, str, int, str]]:
    """What the desk laid aside over ``schedule``, under the rules named here."""
    _, _, held_back = paper_slates(
        path,
        cash,
        config=RebalanceConfig(
            lot_size=LOT,
            min_trade_notional=minimum,
            turnover_deadband=deadband,
            cash_buffer_pct=buffer,
            fit_target_to_capital=False,
        ),
        panel=panel,
        schedule=schedule,
    )
    return held_back


def engine_slates(
    cash: float,
    *,
    deadband: float,
    minimum: float,
    buffer: float,
    panel: MarketPanel = PANEL,
    schedule: dict[int, dict[str, float]] = SCHEDULE,
    cost_model: CostModel = ZERO,
    fitted: bool = False,
    cap: float = DEFAULT_MAX_WEIGHT,
) -> tuple[list[Slate], list[tuple[str, str, int, str]]]:
    """Backtest ``schedule``: the trades per rebalance, and every order held back.

    Costs, the liquidity cap and price limits are off, as they are on the desk
    this is compared with; the T+1 lock is on, as it is on a CN account. With
    ``fitted`` the target is fitted to the equity at each rebalance, and no kept
    name weighs over ``cap``.
    """
    result, by_signal_bar = run_schedule(
        panel,
        schedule,
        PortfolioBacktestConfig(
            initial_cash=cash,
            cost_model=cost_model,
            lot_size=LOT,
            enforce_t_plus_1=True,
            enforce_price_limits=False,
            impact_coeff=0.0,
            max_adv_participation=None,
            turnover_deadband=deadband,
            min_trade_notional=minimum,
            cash_buffer_pct=buffer,
            fit_target_to_capital=fitted,
            fit_max_weight=cap,
        ),
    )
    return [slate(by_signal_bar[bar]) for bar in sorted(schedule)], blocked(result)


def both_paths(
    path: Path,
    cash: float,
    *,
    deadband: float = 0.0,
    minimum: float = 0.0,
    buffer: float = 0.0,
    limits: PreTradeRiskLimits | None = None,
    panel: MarketPanel = PANEL,
    schedule: dict[int, dict[str, float]] = SCHEDULE,
    cost_model: CostModel = ZERO,
    fitted: bool = False,
    cap: float = DEFAULT_MAX_WEIGHT,
) -> tuple[list[Slate], list[Slate], list[Rejections], list[tuple[str, str, int, str]]]:
    """One book on both paths under one rule set.

    Returns the desk's slates, the engine's slates, what the desk rejected and
    what the engine held back. ``fitted`` and ``cap`` are the capital fit and the
    weight it cuts a kept name to.
    """
    config = RebalanceConfig(
        lot_size=LOT,
        min_trade_notional=minimum,
        turnover_deadband=deadband,
        cash_buffer_pct=buffer,
        fit_target_to_capital=fitted,
        fit_max_weight=cap,
    )
    desk, rejections, _ = paper_slates(
        path,
        cash,
        config=config,
        limits=limits,
        panel=panel,
        schedule=schedule,
        cost_model=cost_model,
    )
    engine, held_back = engine_slates(
        cash,
        deadband=deadband,
        minimum=minimum,
        buffer=buffer,
        panel=panel,
        schedule=schedule,
        cost_model=cost_model,
        fitted=fitted,
        cap=cap,
    )
    return desk, engine, rejections, held_back


class TestSameRulesSameOrders:
    @pytest.mark.parametrize("cash", CAPITALS)
    @pytest.mark.parametrize("buffer", BUFFERS)
    @pytest.mark.parametrize("minimum", MINIMUMS)
    @pytest.mark.parametrize("deadband", DEADBANDS)
    def test_under_every_rule_set_of_the_grid_the_two_write_the_same_orders(
        self, tmp_path, deadband, minimum, buffer, cash
    ):
        desk, engine, rejections, _ = both_paths(
            tmp_path, cash, deadband=deadband, minimum=minimum, buffer=buffer
        )

        assert rejections == [[], [], []]
        assert desk == engine

    def test_three_rebalances_worked_out_by_hand(self, tmp_path):
        desk, engine, rejections, held_back = both_paths(tmp_path, 100_000.0, minimum=500.0)

        assert rejections == [[], [], []]
        assert desk == HAND_COMPUTED
        assert engine == desk
        assert held_back == HELD_BY_MINIMUM
        assert desk_held_back(tmp_path / "desk", 100_000.0, minimum=500.0) == HELD_BY_MINIMUM

    @pytest.mark.parametrize("cash", CAPITALS)
    @pytest.mark.parametrize("buffer", BUFFERS)
    @pytest.mark.parametrize("deadband", DEADBANDS)
    def test_the_desk_records_what_the_engine_holds_back(self, tmp_path, deadband, buffer, cash):
        desk = desk_held_back(
            tmp_path / "desk", cash, deadband=deadband, minimum=500.0, buffer=buffer
        )
        _, engine = engine_slates(cash, deadband=deadband, minimum=500.0, buffer=buffer)

        assert desk == engine


class TestTheMinimumOnAHeldBook:
    def test_a_trim_worth_less_than_the_minimum_waits_on_both_paths(self, tmp_path):
        # 300 shares bought at 2.0. At 1.9 the target asks for 200: the 100
        # shares off are worth 190, and wait for a later rebalance.
        panel = flat_cn_panel({"600900": [2.0, 2.0, 1.9, 1.9]})

        desk, engine, rejections, held_back = both_paths(
            tmp_path,
            100_000.0,
            minimum=500.0,
            panel=panel,
            schedule={0: {"600900": 0.006}, 1: {"600900": 0.0044}},
        )

        assert desk == [[("600900", "buy", 300)], []]
        assert engine == desk
        assert rejections == [[], []]
        assert held_back == [("600900", "sell", 100, "min_trade_notional")]

    def test_an_exit_worth_less_than_the_minimum_trades_on_both_paths(self, tmp_path):
        # A lot bought at 5.0 for exactly the minimum, then left by the target
        # at 4.45: 11 % down, inside the gate's collar, and worth 445. A lot no
        # target asks for is sold whatever it is worth.
        panel = flat_cn_panel({"600276": [5.0, 5.0, 4.45, 4.45]})

        desk, engine, rejections, held_back = both_paths(
            tmp_path,
            100_000.0,
            minimum=500.0,
            panel=panel,
            schedule={0: {"600276": 0.006}, 1: {"600276": 0.0}},
        )

        assert desk == [[("600276", "buy", 100)], [("600276", "sell", 100)]]
        assert engine == desk
        assert rejections == [[], []]
        assert held_back == []


class TestEachRuleBites:
    @pytest.mark.parametrize(
        ("rule", "cash"),
        [("minimum", 100_000.0), ("deadband", 100_000.0), ("buffer", 1_000_000.0)],
    )
    def test_a_rule_that_bites_moves_both_slates_alike(self, tmp_path, rule, cash):
        value = {"minimum": 500.0, "deadband": 0.005, "buffer": 0.01}[rule]
        without = both_paths(tmp_path / "without", cash)
        with_rule = both_paths(tmp_path / "with", cash, **{rule: value})

        for desk, engine, rejections, _ in (without, with_rule):
            assert rejections == [[], [], []]
            assert desk == engine
        # The minimum holds back the first buy of two names; the deadband keeps
        # two positions where they are on the second rebalance; the buffer cuts
        # the third target, which asks for 99.5 % of the equity, down to 99 %.
        assert with_rule[1] != without[1]


class TestTheFitOnBothPaths:
    """The capital fit, asked for on both paths under one rule set."""

    PAPER_RULES = {"minimum": 500.0, "buffer": 0.01}
    # Ten names at 10.0 that each ask for one per cent of a 20,000 book: a lot of
    # any of them is five per cent, and the fit keeps the first two.
    TEN_FLAT = {f"{600000 + index}": 0.01 for index in range(10)}

    @pytest.mark.parametrize("cash", CAPITALS)
    @pytest.mark.parametrize("deadband", DEADBANDS)
    def test_under_the_rules_a_paper_account_trades_with_the_fit_on(self, tmp_path, deadband, cash):
        desk, engine, rejections, _ = both_paths(
            tmp_path, cash, deadband=deadband, fitted=True, **self.PAPER_RULES
        )

        assert rejections == [[], [], []]
        assert desk == engine

    def test_the_fit_moves_both_slates_alike(self, tmp_path):
        without = both_paths(tmp_path / "without", 100_000.0, deadband=0.005, **self.PAPER_RULES)
        with_fit = both_paths(
            tmp_path / "with", 100_000.0, deadband=0.005, fitted=True, **self.PAPER_RULES
        )

        for desk, engine, rejections, _ in (without, with_fit):
            assert rejections == [[], [], []]
            assert desk == engine
        assert without[0][0] == HAND_COMPUTED[0]
        assert with_fit[0][0] == FITTED_BY_HAND
        assert with_fit[0] != without[0]

    def test_a_named_cap_reaches_both_paths(self, tmp_path):
        wider = both_paths(tmp_path / "wider", 100_000.0, fitted=True, cap=0.25, **self.PAPER_RULES)
        narrower = both_paths(
            tmp_path / "narrower", 100_000.0, fitted=True, cap=0.12, **self.PAPER_RULES
        )

        for desk, engine, rejections, _ in (wider, narrower):
            assert rejections == [[], [], []]
            assert desk == engine
        assert wider[0][0] == FITTED_BY_HAND
        assert narrower[0] != wider[0]

    def test_a_small_book_holds_two_names_on_both_paths_and_none_without_the_fit(self, tmp_path):
        panel = flat_cn_panel({symbol: [10.0] * 4 for symbol in self.TEN_FLAT})
        rules = {
            **self.PAPER_RULES,
            "deadband": 0.005,
            "panel": panel,
            "schedule": {0: self.TEN_FLAT},
        }

        without = both_paths(tmp_path / "without", 20_000.0, **rules)
        with_fit = both_paths(tmp_path / "with", 20_000.0, fitted=True, **rules)

        assert without[0] == without[1] == [[]]
        assert with_fit[2] == [[]]
        assert with_fit[3] == []
        assert with_fit[0] == with_fit[1] == [[("600000", "buy", 100), ("600001", "buy", 100)]]

    def test_a_held_name_the_fit_passes_over_leaves_the_book_on_both_paths(self, tmp_path):
        # The first target can be held as asked for, so both names are bought. The
        # second asks 0.4 % for the name held at 0.52 %, inside the deadband. The
        # fit has no room for it once the other name, at 1.96 lots, is kept: it is
        # sold, and the other name takes a second lot. Without the fit the deadband
        # keeps both names where they are, and nothing trades.
        panel = flat_cn_panel({"600000": [200.0] * 3, "600036": [10.4] * 3})
        rules = {
            **self.PAPER_RULES,
            "deadband": 0.005,
            "panel": panel,
            "schedule": {
                0: {"600000": 0.196, "600036": 0.0052},
                1: {"600000": 0.196, "600036": 0.004},
            },
        }

        without = both_paths(tmp_path / "without", 200_000.0, **rules)
        with_fit = both_paths(tmp_path / "with", 200_000.0, fitted=True, **rules)

        assert without[2] == with_fit[2] == [[], []]
        assert (
            without[0]
            == without[1]
            == [
                [("600000", "buy", 100), ("600036", "buy", 100)],
                [],
            ]
        )
        assert (
            with_fit[0]
            == with_fit[1]
            == [
                [("600000", "buy", 100), ("600036", "buy", 100)],
                [("600000", "buy", 100), ("600036", "sell", 100)],
            ]
        )


class TestStatedDifferences:
    """Where the two paths settle the same situation differently."""

    ONE_NAME = {"600519": [10.0, 10.0]}
    EVERY_LAST_YUAN = {0: {"600519": 1.0}}
    # The gate's single-order and single-weight caps are 25 % of the equity.
    NO_CONCENTRATION_CAP = PreTradeRiskLimits(max_single_order_pct=1.0, max_single_weight=1.0)

    def _one_name(self, tmp_path, **rules):
        return both_paths(
            tmp_path,
            100_000.0,
            panel=flat_cn_panel(self.ONE_NAME),
            schedule=self.EVERY_LAST_YUAN,
            limits=self.NO_CONCENTRATION_CAP,
            cost_model=CN_STOCK,
            **rules,
        )

    def test_a_buy_cash_is_short_of_is_cut_by_the_engine_and_rejected_by_the_desk(self, tmp_path):
        # Every last yuan into one name at 10.0: 10,000 shares. With the desk's
        # cost model the buy comes to 100,131 with slippage and commission, over
        # the cash. The engine buys the 9,900 shares cash covers; the desk sends
        # the order and rejects it whole.
        desk, engine, rejections, held_back = self._one_name(tmp_path)

        assert rejections == [[("600519", ("insufficient_cash_post_costs",))]]
        assert desk == [[]]
        assert engine == [[("600519", "buy", 9_900)]]
        assert held_back == []

    def test_a_cash_buffer_settles_it_the_same_way_on_both_paths(self, tmp_path):
        # One per cent held back: the target is 9,900 shares before it is priced.
        desk, engine, rejections, _ = self._one_name(tmp_path, buffer=0.01)

        assert rejections == [[]]
        assert desk == engine == [[("600519", "buy", 9_900)]]

    def test_the_two_paths_do_not_start_from_the_same_rules(self, tmp_path):
        # A backtest request keeps the run it had: no minimum trade amount, no cash
        # buffer and no capital fit. A paper account fits its target by default,
        # on top of a minimum of 500 and a buffer of 1 %, so its first slate is the
        # fitted one and a backtest places the two orders the minimum leaves out.
        desk, rejections, _ = paper_slates(tmp_path, 100_000.0)
        engine, _ = engine_slates(cash=100_000.0, deadband=0.01, minimum=0.0, buffer=0.0)

        assert rejections == [[], [], []]
        assert desk[0] == FITTED_BY_HAND
        assert engine[0] == sorted(
            [*HAND_COMPUTED[0], ("000001", "buy", 100), ("600941", "buy", 100)]
        )


def test_the_desks_own_cost_model_changes_no_order(tmp_path):
    # The rules a paper account trades under, with the cost model its broker
    # fills at. The desk books each fill rounded to four decimals, so the two
    # paths no longer read the same equity to the last digit: on this book by
    # at most 0.00007 CNY at a rebalance, and from the second rebalance on every
    # name that trades sits at least 7 shares off a lot boundary. The first is
    # planned before any fill, at the same equity on both paths.
    desk, engine, rejections, _ = both_paths(
        tmp_path, 100_000.0, deadband=0.005, minimum=500.0, buffer=0.01, cost_model=CN_STOCK
    )

    assert rejections == [[], [], []]
    assert desk == engine
    assert desk[0] == HAND_COMPUTED[0]
