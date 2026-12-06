"""A target book fitted to the equity that has to hold it in whole lots.

Rounded name by name, a book of small weights holds only the names whose lots
are cheap enough and leaves the rest of its weight in cash. ``capital_fit.py``
takes the other way round: the names are chosen so that each one the book keeps
is affordable once the kept names are scaled up to the gross the whole target
asked for. The tests here cover the rule on its own, the choice of names, the
scaling, the single-name cap and the reading, and that a book it returns holds
every name it kept.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from app.quant.portfolio.capital_fit import (
    DEFAULT_MAX_WEIGHT,
    CapitalFit,
    capital_fit_block,
    capital_fit_summary,
    fit_target_to_capital,
    smallest_holding_weight,
)
from app.quant.portfolio.lot_fit import lot_fit

EQUITY = 100_000.0
LOT = 100
CAP = 0.25
EMPTY = CapitalFit(0, 0, 0.0, 0.0, 0.0, 0.0, 0, CAP)
CAPPED_BOOK = {"HEAVY": 0.2, "LIGHT": 0.02, "OUT": 0.01}
CAPPED_PRICES = {"HEAVY": 100.0, "LIGHT": 10.0, "OUT": 150.0}


def _assert_reading(reading: CapitalFit, **expected: float) -> None:
    """``reading`` against ``EMPTY`` with the given fields replaced.

    Counts are compared as they are, the rest to rounding: a weight is a sum
    taken in some order, and the order is not what a test is about.
    """
    for name, value in {**EMPTY.__dict__, **expected}.items():
        if isinstance(value, int):
            assert getattr(reading, name) == value, name
        else:
            assert getattr(reading, name) == pytest.approx(value), name


def _random_book(rng: np.random.Generator, size: int, **scale: float):
    """``size`` names with drawn weights and prices, and the arrays they came from."""
    weights = rng.dirichlet(np.ones(size) * scale.get("concentration", 1.0))
    drawn = np.exp(rng.uniform(np.log(2.0), np.log(900.0), size))
    names = [f"S{index:02d}" for index in range(size)]
    book = dict(zip(names, (float(w) for w in weights), strict=True))
    prices = dict(zip(names, (float(p) for p in drawn), strict=True))
    return book, prices, weights


def _smallest(prices: dict[str, float], minimum: float, equity: float) -> np.ndarray:
    """What holding each name costs, in the order of the sorted names."""
    return np.array(
        [smallest_holding_weight(prices[name], LOT, minimum, equity) for name in sorted(prices)]
    )


def _prefix_weight(weights: np.ndarray, ratio: np.ndarray, gross: float) -> float:
    """What taking names in ratio order and stopping at the first misfit keeps."""
    kept = 0.0
    for index in np.argsort(-ratio, kind="stable"):
        if kept + weights[index] > gross * ratio[index] * (1.0 + 1e-12):
            return kept
        kept += weights[index]
    return kept


def _prices_about_every_whole_number_of_lots(minimum: float, lot_size: int) -> list[float]:
    """Prices at and beside each whole number of lots the minimum can be, and a few awkward ones.

    The minimum over the value of a lot is a whole number at ``base / lots`` and at
    ``base * lots``. The prices beside each are one and two floats from it, and a
    hair from it in decimal terms.
    """
    base = max(minimum, 1e-3) / lot_size
    prices: list[float] = []
    for lots in range(1, 41):
        for exact in (base / lots, base * lots):
            for steps in range(-2, 3):
                value = exact
                for _ in range(abs(steps)):
                    value = float(np.nextafter(value, np.inf if steps > 0 else -np.inf))
                prices.append(value)
            prices.extend(exact * (1.0 + offset) for offset in (-1e-9, -1e-12, 1e-12, 1e-9))
    return prices + [0.01, 0.07, 0.1, 0.29, 1 / 3, 2.5, 5.0, 19.99, 4.999999999, 5.000000001]


class TestSmallestHoldingWeight:
    """The weight a name needs before a book built from cash can hold it."""

    def test_one_lot_as_a_share_of_the_equity(self):
        assert smallest_holding_weight(10.0, LOT, 0.0, EQUITY) == pytest.approx(0.01)
        assert smallest_holding_weight(1500.0, LOT, 0.0, EQUITY) == pytest.approx(1.5)

    def test_the_minimum_trade_amount_asks_for_lots_worth_it(self):
        # A lot is worth 250, so one lot is an order under the minimum of 500.
        assert smallest_holding_weight(2.5, LOT, 500.0, EQUITY) == pytest.approx(0.005)
        # Without a minimum one lot is enough.
        assert smallest_holding_weight(2.5, LOT, 0.0, EQUITY) == pytest.approx(0.0025)

    def test_a_lot_worth_exactly_the_minimum_stays_one_lot(self):
        assert smallest_holding_weight(5.0, LOT, 500.0, EQUITY) == pytest.approx(0.005)

    def test_a_lot_a_hair_under_the_minimum_needs_a_second_one(self):
        assert smallest_holding_weight(5.0 - 1e-9, LOT, 500.0, EQUITY) == pytest.approx(0.01)

    @pytest.mark.parametrize("lot_size", [1, 100])
    @pytest.mark.parametrize("minimum", [0.0, 1.0, 500.0])
    def test_it_is_the_least_lots_whose_order_reads_as_worth_the_minimum(self, lot_size, minimum):
        # Counted up from one lot, with the worth read as an order reads it. The
        # quotient of the minimum by the value of a lot is rounded, so the count is
        # taken from the product and not from the quotient.
        for price in _prices_about_every_whole_number_of_lots(minimum, lot_size):
            lots = 1
            while lots * lot_size * price < minimum:
                lots += 1
            held = smallest_holding_weight(price, lot_size, minimum, 1.0)
            assert held == lots * lot_size * price, price

    @pytest.mark.parametrize(
        ("price", "lot_size", "minimum", "equity", "message"),
        [
            (0.0, LOT, 0.0, EQUITY, "price must be positive"),
            (-10.0, LOT, 0.0, EQUITY, "price must be positive"),
            (10.0, 0, 0.0, EQUITY, "lot_size must be positive"),
            (10.0, LOT, -1.0, EQUITY, "min_trade_notional must be non-negative"),
            (10.0, LOT, 0.0, 0.0, "equity must be positive"),
        ],
    )
    def test_refuses_what_it_cannot_read(self, price, lot_size, minimum, equity, message):
        with pytest.raises(ValueError, match=message):
            smallest_holding_weight(price, lot_size, minimum, equity)


class TestTheChoiceOfNames:
    """Which names the fitted book keeps, and at what weight."""

    def test_a_book_the_equity_already_holds_comes_back_as_it_went_in(self):
        # Lots are worth 0.01, 0.001 and 0.05 of the equity; every weight is above,
        # and under the cap of 0.25 the book keeps to when none is named.
        book = {"A": 0.10, "B": 0.15, "C": 0.20}
        prices = {"A": 10.0, "B": 1.0, "C": 50.0}

        fitted, reading = fit_target_to_capital(book, prices, EQUITY, lot_size=LOT)

        assert fitted.to_dict() == pytest.approx(book)
        _assert_reading(
            reading,
            target_names=3,
            kept_names=3,
            target_gross=0.45,
            kept_weight=0.45,
            gross=0.45,
            scale=1.0,
        )

    def test_a_name_that_fits_beside_no_other_is_left_out_and_the_rest_scaled(self):
        # BIG's lot is worth 0.10 of the equity and it carries 0.20. CHEAP asks
        # for 0.004, which is 400, for a lot worth 500, and MID for 0.01, which
        # is 1,000, for a lot worth 2,000. Rounded name by name neither is held.
        # Beside BIG they would be scaled by 1.05 and by 1.02, and stay under a
        # lot, so they are left out and BIG takes the gross the three asked for.
        book = {"BIG": 0.20, "CHEAP": 0.004, "MID": 0.01}
        prices = {"BIG": 100.0, "CHEAP": 5.0, "MID": 20.0}

        fitted, reading = fit_target_to_capital(book, prices, EQUITY, lot_size=LOT)

        assert fitted.to_dict() == pytest.approx({"BIG": 0.214, "CHEAP": 0.0, "MID": 0.0})
        _assert_reading(
            reading,
            target_names=3,
            kept_names=1,
            target_gross=0.214,
            kept_weight=0.2,
            gross=0.214,
            scale=1.07,
        )

    def test_ten_names_no_one_of_which_is_affordable_become_five_that_are(self):
        # Each name asks for 0.01 and its lot is worth 0.02: rounded name by
        # name none is held and the tenth of the book stays in cash. Half the
        # names at twice the weight carry the whole tenth.
        names = [f"N{index:02d}" for index in range(10)]
        book = dict.fromkeys(names, 0.01)
        prices = dict.fromkeys(names, 20.0)

        fitted, reading = fit_target_to_capital(book, prices, EQUITY, lot_size=LOT)

        held = fitted[fitted > 0.0]
        # Names that tie are taken by name, so the pass does not depend on the book's order.
        assert list(held.index) == names[:5]
        assert set(held.round(12)) == {0.02}
        _assert_reading(
            reading,
            target_names=10,
            kept_names=5,
            target_gross=0.1,
            kept_weight=0.05,
            gross=0.1,
            scale=2.0,
        )

    def test_a_name_that_does_not_fit_is_passed_over_and_the_names_after_it_kept(self):
        # LIGHT carries 0.05 for a lot worth 0.01 of the equity, HEAVY 0.14 for
        # a lot worth 0.25 and AFTER 0.03 for a lot worth 0.08. Taking names
        # in the order of weight per lot and stopping at the first that does
        # not fit would keep LIGHT alone: with HEAVY after it, 0.19 is over
        # the 0.1232 its ratio allows. HEAVY is passed over instead, and AFTER
        # fits: 0.08 is within the 0.0825 its ratio allows. Every lot is worth
        # less than the cap, so the cap is no part of what is read here.
        book = {"LIGHT": 0.05, "HEAVY": 0.14, "AFTER": 0.03}
        prices = {"LIGHT": 10.0, "HEAVY": 250.0, "AFTER": 80.0}

        fitted, reading = fit_target_to_capital(book, prices, EQUITY, lot_size=LOT)

        assert fitted.to_dict() == pytest.approx({"LIGHT": 0.1375, "HEAVY": 0.0, "AFTER": 0.0825})
        _assert_reading(
            reading,
            target_names=3,
            kept_names=2,
            target_gross=0.22,
            kept_weight=0.08,
            gross=0.22,
            scale=2.75,
        )

    def test_a_name_exactly_at_its_lot_is_kept(self):
        fitted, reading = fit_target_to_capital({"A": 0.01}, {"A": 10.0}, EQUITY, lot_size=LOT)

        assert float(fitted["A"]) == pytest.approx(0.01)
        _assert_reading(
            reading,
            target_names=1,
            kept_names=1,
            target_gross=0.01,
            kept_weight=0.01,
            gross=0.01,
            scale=1.0,
        )

    def test_the_book_is_not_invested_beyond_the_gross_it_was_given(self):
        # The two names could carry more; the target asked for 0.2.
        fitted, reading = fit_target_to_capital(
            {"A": 0.1, "B": 0.1}, {"A": 10.0, "B": 10.0}, EQUITY, lot_size=LOT, max_gross=1.0
        )

        assert float(fitted.sum()) == pytest.approx(0.2)
        _assert_reading(
            reading,
            target_names=2,
            kept_names=2,
            target_gross=0.2,
            kept_weight=0.2,
            gross=0.2,
            scale=1.0,
        )

    def test_a_book_over_max_gross_is_cut_to_it_in_the_proportions_of_the_target(self):
        # The two names ask for 0.30 together and may invest 0.20: each keeps its share.
        fitted, reading = fit_target_to_capital(
            {"A": 0.12, "B": 0.18}, {"A": 1.0, "B": 1.0}, EQUITY, lot_size=LOT, max_gross=0.2
        )

        assert fitted.to_dict() == pytest.approx({"A": 0.08, "B": 0.12})
        _assert_reading(
            reading,
            target_names=2,
            kept_names=2,
            target_gross=0.30,
            kept_weight=0.30,
            gross=0.2,
            scale=0.2 / 0.30,
        )

    def test_a_book_over_max_gross_keeps_only_what_the_cut_gross_can_hold(self):
        # Six names ask for 0.30 each and each needs 0.20 to be held, so the
        # names kept may weigh 1.5 times the gross the book may invest. Under
        # the gross the book asked for, 1.80, that is 2.70 and all six would be
        # kept and scaled to 0.15, under a lot. Under the 0.90 it may invest
        # that is 1.35, which holds four, at 0.225.
        names = [f"N{index:02d}" for index in range(6)]
        book = dict.fromkeys(names, 0.30)
        prices = dict.fromkeys(names, 200.0)

        fitted, reading = fit_target_to_capital(book, prices, EQUITY, lot_size=LOT, max_gross=0.9)

        assert list(fitted[fitted > 0.0].index) == names[:4]
        assert set(fitted[fitted > 0.0].round(12)) == {0.225}
        _assert_reading(
            reading,
            target_names=6,
            kept_names=4,
            target_gross=1.8,
            kept_weight=1.2,
            gross=0.9,
            scale=0.75,
        )

    def test_the_minimum_trade_amount_decides_what_a_book_from_cash_can_open(self):
        # One lot is worth 250 and the weight asks for 0.004, which is 400: a
        # lot it can afford, but an order under the minimum of 500. Two lots are
        # 0.005, over what the name's share of the target comes to when scaled.
        book = {"A": 0.004}
        prices = {"A": 2.5}

        alone, without = fit_target_to_capital(book, prices, EQUITY, lot_size=LOT)
        fitted, with_minimum = fit_target_to_capital(
            book, prices, EQUITY, lot_size=LOT, min_trade_notional=500.0
        )

        assert (without.kept_names, float(alone["A"])) == (1, pytest.approx(0.004))
        assert (with_minimum.kept_names, float(fitted["A"])) == (0, 0.0)
        _assert_reading(with_minimum, target_names=1, kept_names=0, target_gross=0.004)


class TestTheSingleNameCap:
    """The fitted book keeps to one limit on the weight of a name."""

    def test_a_name_scaled_past_the_cap_is_cut_to_it(self):
        # OUT is left out, so HEAVY and LIGHT are scaled by 0.23 / 0.22. HEAVY
        # would go to 0.209, over a cap of 0.2; LIGHT stays under it.
        fitted, reading = fit_target_to_capital(
            CAPPED_BOOK, CAPPED_PRICES, EQUITY, lot_size=LOT, max_weight=0.2
        )

        assert fitted.to_dict() == pytest.approx({"HEAVY": 0.2, "LIGHT": 0.0209090909, "OUT": 0.0})
        _assert_reading(
            reading,
            target_names=3,
            kept_names=2,
            target_gross=0.23,
            kept_weight=0.22,
            gross=0.2 + 0.0209090909,
            scale=0.23 / 0.22,
            capped_names=1,
            max_weight=0.2,
        )

    def test_a_name_whose_lot_is_worth_more_than_the_cap_is_left_out(self):
        # BIG's lot is worth 0.30 of the equity: held, it would be over the
        # default cap of 0.25 before any scaling.
        book = {"BIG": 0.3}
        prices = {"BIG": 300.0}

        fitted, reading = fit_target_to_capital(book, prices, EQUITY, lot_size=LOT)

        assert float(fitted["BIG"]) == 0.0
        _assert_reading(reading, target_names=1, kept_names=0, target_gross=0.3)

        refitted, wider = fit_target_to_capital(book, prices, EQUITY, lot_size=LOT, max_weight=1.0)
        assert float(refitted["BIG"]) == pytest.approx(0.3)
        _assert_reading(
            wider,
            target_names=1,
            kept_names=1,
            target_gross=0.3,
            kept_weight=0.3,
            gross=0.3,
            scale=1.0,
            max_weight=1.0,
        )

    def test_a_held_name_over_the_default_cap_is_cut_to_it_and_counted(self):
        # No cap is named, so the book keeps to the default one, which is the
        # limit the paper risk gate holds a book to. C's lot is worth 0.05 and
        # it carries 0.30: affordable, and over the cap before any scaling.
        assert DEFAULT_MAX_WEIGHT == 0.25
        book = {"A": 0.10, "B": 0.20, "C": 0.30}
        prices = {"A": 10.0, "B": 1.0, "C": 50.0}

        fitted, reading = fit_target_to_capital(book, prices, EQUITY, lot_size=LOT)

        assert fitted.to_dict() == pytest.approx({"A": 0.10, "B": 0.20, "C": 0.25})
        _assert_reading(
            reading,
            target_names=3,
            kept_names=3,
            target_gross=0.6,
            kept_weight=0.6,
            gross=0.55,
            scale=1.0,
            capped_names=1,
        )

    @pytest.mark.parametrize("max_weight", [0.0, -0.1, 1.01])
    def test_refuses_a_cap_that_is_no_share_of_a_book(self, max_weight):
        with pytest.raises(ValueError, match="max_weight must be in"):
            fit_target_to_capital(
                CAPPED_BOOK, CAPPED_PRICES, EQUITY, lot_size=LOT, max_weight=max_weight
            )


class TestWhatTheRuleLeavesAlone:
    def test_a_name_without_a_price_keeps_its_weight_and_is_not_counted(self):
        fitted, reading = fit_target_to_capital(
            {"A": 0.1, "B": 0.2}, {"A": 10.0}, EQUITY, lot_size=LOT
        )

        assert fitted.to_dict() == pytest.approx({"A": 0.1, "B": 0.2})
        _assert_reading(
            reading,
            target_names=1,
            kept_names=1,
            target_gross=0.1,
            kept_weight=0.1,
            gross=0.1,
            scale=1.0,
        )

    @pytest.mark.parametrize("book", [{}, {"A": 0.0}, {"A": -0.1}])
    def test_a_book_of_cash_alone_reads_empty(self, book):
        fitted, reading = fit_target_to_capital(book, {"A": 10.0}, EQUITY, lot_size=LOT)

        assert fitted.to_dict() == pytest.approx(dict.fromkeys(book, 0.0))
        assert reading == EMPTY

    def test_no_equity_holds_no_name(self):
        fitted, reading = fit_target_to_capital({"A": 0.1}, {"A": 10.0}, 0.0, lot_size=LOT)

        assert fitted.to_dict() == pytest.approx({"A": 0.0})
        assert reading == EMPTY

    def test_refuses_a_non_positive_max_gross(self):
        with pytest.raises(ValueError, match="max_gross must be positive"):
            fit_target_to_capital({"A": 0.1}, {"A": 10.0}, EQUITY, lot_size=LOT, max_gross=0.0)

    @pytest.mark.parametrize("lot_size", [0, -100])
    def test_refuses_a_non_positive_lot(self, lot_size):
        with pytest.raises(ValueError, match="lot_size must be positive"):
            fit_target_to_capital({"A": 0.1}, {"A": 10.0}, EQUITY, lot_size=lot_size)

    def test_refuses_a_negative_minimum(self):
        with pytest.raises(ValueError, match="min_trade_notional must be non-negative"):
            fit_target_to_capital(
                {"A": 0.1}, {"A": 10.0}, EQUITY, lot_size=LOT, min_trade_notional=-1.0
            )

    def test_the_book_and_the_prices_it_was_given_are_not_changed(self):
        book = pd.Series(CAPPED_BOOK, name="target")
        prices = pd.Series(CAPPED_PRICES, name="open")
        book_before, prices_before = book.copy(), prices.copy()

        fitted, _ = fit_target_to_capital(book, prices, EQUITY, lot_size=LOT)

        pd.testing.assert_series_equal(book, book_before)
        pd.testing.assert_series_equal(prices, prices_before)
        # The fitted book is a new series, in the order and under the name it was given.
        assert fitted is not book
        assert list(fitted.index) == list(book.index)
        assert fitted.name == "target"


class TestThePassDoesNotDependOnTheOrderOfTheBook:
    @pytest.mark.parametrize("seed", range(12))
    def test_a_book_written_in_another_order_is_fitted_the_same(self, seed):
        rng = np.random.default_rng(seed)
        book, prices, _ = _random_book(rng, 60)

        shuffled = sorted(book)
        rng.shuffle(shuffled)
        other = {name: book[name] for name in shuffled}
        other_prices = {name: prices[name] for name in reversed(shuffled)}

        fitted, reading = fit_target_to_capital(book, prices, 400_000.0, lot_size=LOT)
        refitted, other_reading = fit_target_to_capital(
            other, other_prices, 400_000.0, lot_size=LOT
        )

        assert fitted.sort_index().to_dict() == pytest.approx(refitted.sort_index().to_dict())
        assert reading == other_reading


class TestRandomBooks:
    """Books the seed draws: the rule keeps to its word on every one of them."""

    @pytest.mark.parametrize("seed", range(40))
    def test_every_name_the_book_keeps_is_affordable_and_nothing_else_is(self, seed):
        rng = np.random.default_rng(100 + seed)
        book, prices, weights = _random_book(rng, 40, concentration=0.5)
        equity = float(rng.uniform(50_000.0, 3_000_000.0))
        minimum = float(rng.choice([0.0, 500.0]))
        cap = float(rng.choice([0.05, CAP, 1.0]))

        fitted, reading = fit_target_to_capital(
            book, prices, equity, lot_size=LOT, min_trade_notional=minimum, max_weight=cap
        )

        smallest = _smallest(prices, minimum, equity)
        held = np.array([float(fitted[name]) for name in sorted(book)])
        kept = held > 0.0
        assert int(kept.sum()) == reading.kept_names
        assert reading.target_names == 40
        # A name is kept only when its weight covers what holding it costs...
        assert np.all(held[kept] >= smallest[kept] * (1.0 - 1e-9))
        assert np.all(held <= cap + 1e-12)
        # ...and between them the kept names carry the gross the reading names.
        assert held.sum() == pytest.approx(reading.gross, rel=1e-9, abs=1e-12)
        assert reading.gross <= reading.target_gross * (1.0 + 1e-9) + 1e-12
        assert reading.kept_weight == pytest.approx(weights[kept].sum(), rel=1e-9, abs=1e-15)

    def test_the_book_keeps_every_name_that_rounding_alone_would_have_held(self):
        for seed in range(100):
            rng = np.random.default_rng(5_000 + seed)
            book, prices, _ = _random_book(rng, 40, concentration=0.5)
            equity = float(rng.uniform(50_000.0, 3_000_000.0))
            minimum = float(rng.choice([0.0, 500.0]))

            _, reading = fit_target_to_capital(
                book, prices, equity, lot_size=LOT, min_trade_notional=minimum, max_weight=1.0
            )
            rounded = lot_fit(book, prices, equity, lot_size=LOT, min_trade_notional=minimum)

            held_by_rounding = 1.0 - rounded.below_lot_weight - rounded.below_min_weight
            assert reading.kept_weight >= held_by_rounding - 1e-9

    def test_the_pass_keeps_at_least_what_stopping_at_the_first_misfit_would(self):
        wider = 0
        for seed in range(200):
            rng = np.random.default_rng(9_000 + seed)
            book, prices, weights = _random_book(rng, int(rng.integers(3, 60)), concentration=0.4)
            equity = float(rng.uniform(50_000.0, 3_000_000.0))
            minimum = float(rng.choice([0.0, 500.0]))

            _, reading = fit_target_to_capital(
                book, prices, equity, lot_size=LOT, min_trade_notional=minimum, max_weight=1.0
            )

            smallest = _smallest(prices, minimum, equity)
            prefix = _prefix_weight(weights, weights / smallest, float(weights.sum()))
            assert reading.kept_weight >= prefix - 1e-12
            wider += reading.kept_weight > prefix + 1e-12

        # Passing a name over is worth a test only if it happens.
        assert wider > 0

    def test_a_fitted_book_reads_as_one_whole_lots_leave_nothing_out_of(self):
        rng = np.random.default_rng(77)
        carries_more = 0

        for _ in range(60):
            book, prices, _ = _random_book(rng, 50)
            equity = float(rng.uniform(100_000.0, 2_000_000.0))
            minimum = float(rng.choice([0.0, 500.0]))

            fitted, _ = fit_target_to_capital(
                book, prices, equity, lot_size=LOT, min_trade_notional=minimum
            )

            reading = lot_fit(fitted, prices, equity, lot_size=LOT, min_trade_notional=minimum)
            # Every name of the fitted book holds at least the lots the minimum asks for.
            assert reading.below_lot_names + reading.below_min_names == 0
            assert reading.target_names == int((fitted > 0.0).sum())
            rounded = lot_fit(book, prices, equity, lot_size=LOT, min_trade_notional=minimum)
            carries_more += (
                reading.target_gross > 1.0 - rounded.below_lot_weight - rounded.below_min_weight
            )

        assert carries_more > 0


class TestTheReadingOnTheWire:
    FIT = CapitalFit(300, 111, 0.8619, 0.7243, 0.7895, 1.19, 0, CAP)

    def test_the_block_states_the_equity_and_the_lot_size_it_was_taken_at(self):
        block = capital_fit_block(self.FIT, equity=1_000_000.0, lot_size=LOT)

        assert block == {"equity": 1_000_000.0, "lot_size": LOT, **self.FIT.as_dict()}
        assert set(block) == set(self.FIT.__dict__) | {"equity", "lot_size"}

    def test_the_summary_averages_over_the_rebalances_that_had_a_target(self):
        second = CapitalFit(300, 170, 0.9, 0.8039, 0.819, 1.072, 2, CAP)

        summary = capital_fit_summary(
            [("2025-01-03", EMPTY), ("2025-02-03", self.FIT), ("2025-03-03", second)],
            applied=True,
            max_weight=CAP,
        )

        assert summary["applied"] is True
        assert summary["rebalances"] == 3
        assert summary["idle_rebalances"] == 1
        assert summary["first_target_date"] == "2025-02-03"
        assert summary["avg_target_names"] == 300.0
        assert summary["avg_kept_names"] == 140.5
        # The share of the target's weight the kept names carry, rebalance by rebalance.
        shares = (0.7243 / 0.8619, 0.8039 / 0.9)
        assert summary["avg_kept_share"] == round(sum(shares) / 2, 6)
        assert summary["avg_scale"] == round((1.19 + 1.072) / 2, 6)
        assert summary["avg_gross"] == round((0.7895 + 0.819) / 2, 6)
        assert summary["capped_names_total"] == 2
        assert summary["max_weight"] == CAP
        assert summary["last"] == {"date": "2025-03-03", **second.as_dict()}

    def test_a_run_that_never_had_a_target_reads_zeros(self):
        summary = capital_fit_summary([("2025-01-03", EMPTY)], applied=True, max_weight=CAP)

        assert summary["applied"] is True
        assert summary["rebalances"] == 1
        assert summary["idle_rebalances"] == 1
        assert summary["first_target_date"] is None
        assert summary["last"] is None
        assert summary["avg_kept_share"] == 0.0
        assert summary["capped_names_total"] == 0

    def test_a_run_without_rebalances_reads_zeros(self):
        summary = capital_fit_summary([], applied=True, max_weight=0.2)

        assert (summary["rebalances"], summary["last"]) == (0, None)
        assert summary["max_weight"] == 0.2

    def test_a_run_the_rule_did_not_run_in_says_so_and_nothing_else(self):
        rows = [("2025-01-03", self.FIT)]

        assert capital_fit_summary(rows, applied=False, max_weight=CAP) == {"applied": False}
        assert capital_fit_summary([], applied=False, max_weight=CAP) == {"applied": False}
