"""Levels, range, backdrop and fair value."""

import math
from datetime import UTC, date, datetime, timedelta

import numpy as np
import pandas as pd
import pytest
from conftest import FakeVendor, Time, make_bars
from test_options import CLOSE
from test_pipeline import healthy

from luck_or_skill.config import ValuationConfig
from luck_or_skill.data.base import NoData
from luck_or_skill.data.market import MarketData
from luck_or_skill.data.providers.yahoo import YahooProvider
from luck_or_skill.indicators.backdrop import DOLLAR, NAMES, VIX, YIELD, drivers
from luck_or_skill.indicators.levels import find_levels, likely_range, yearly_volatility
from luck_or_skill.indicators.value import earnings_value, fair_value, next_year_earnings, yearly_pe
from luck_or_skill.models import EpsEstimate, Fundamentals, PriceTargets
from luck_or_skill.pipeline import Analyst
from luck_or_skill.render.markdown import report

NOW = CLOSE + timedelta(hours=10)
CONFIG = ValuationConfig()


def wave(n=252, middle=100.0, size=10.0, period=40):
    return [middle + size * math.sin(2 * math.pi * i / period) for i in range(n)]


# Support and resistance ------------------------------------------------------------


def test_zones_sit_where_the_price_kept_turning():
    levels = find_levels(make_bars(wave()).df(), 100.5)
    support, resistance = levels.supports[-1], levels.resistances[-1]
    assert support.low == pytest.approx(89, abs=0.01)  # the lows are 1 below the closes
    assert resistance.high == pytest.approx(111, abs=0.01)
    assert support.turns == resistance.turns == 6
    assert "52-week low" in support.marks
    assert "52-week high" in resistance.marks


def test_zones_never_overlap_the_price():
    frame = make_bars(wave()).df()
    for price in (85, 89, 95, 100, 111, 120):
        levels = find_levels(frame, price)
        assert all(z.high < price for z in levels.supports)
        assert all(z.low > price for z in levels.resistances)
        assert levels.inside is None or levels.inside.low <= price <= levels.inside.high


def test_price_above_everything_has_no_resistance():
    levels = find_levels(make_bars(wave()).df(), 150)
    assert levels.resistances == []
    assert levels.supports[0].high < 150


def test_a_turn_needs_five_bars_after_it():
    closes = [100.0] * 100 + [100, 104, 108, 112, 108, 104]
    levels = find_levels(make_bars(closes).df(), 104)
    top = next(z for z in levels.resistances if z.high == 113)
    assert top.turns == 0  # only there as the 52-week high


@pytest.mark.parametrize("closes", [[100.0] * 59, [100.0] * 100])
def test_no_levels_without_history_or_movement(closes):
    assert find_levels(make_bars(closes, spread=0).df(), 100) is None


def test_range_widens_with_time_and_volatility():
    low, high = likely_range(100, 0.4, 63, 1)
    assert (low, high) == pytest.approx((100 * math.exp(-0.2), 100 * math.exp(0.2)))
    assert likely_range(100, 0.4, 63, 2)[1] > high


def test_yearly_volatility():
    closes = [100 * 1.01 ** (i % 2) for i in range(101)]
    expected = np.std([math.log(1.01), -math.log(1.01)] * 30, ddof=1) * math.sqrt(252)
    assert yearly_volatility(make_bars(closes).df()) == pytest.approx(expected)
    assert yearly_volatility(make_bars([100.0] * 100).df()) is None


# Market backdrop -------------------------------------------------------------------


def walk(n=900, seed=0, size=0.01):
    return np.cumsum(np.random.default_rng(seed).normal(0, size, n))


def frame_of(values, end=CLOSE):
    return make_bars(list(values), end=end, spread=0.0).df()


def test_a_ticker_that_mirrors_the_vix():
    steps = walk()
    steps[-28:] = steps[-29] + np.linspace(0.01, 0.4, 28)  # the VIX has just jumped
    own, vix = frame_of(100 * np.exp(-0.5 * steps)), frame_of(20 * np.exp(steps))
    (d,) = drivers(own, {VIX: vix})
    assert d.link == pytest.approx(-1, abs=0.01)
    assert d.change > 30
    assert d.push == -1
    assert d.if_against < 0 < d.if_helpful


def test_unrelated_markets_have_no_effect():
    own = frame_of(100 * np.exp(walk(seed=1)))
    (d,) = drivers(own, {DOLLAR: frame_of(100 * np.exp(walk(seed=2)))})
    assert abs(d.link) < 0.2
    assert (d.push, d.if_against, d.if_helpful) == (0, None, None)


def test_yield_changes_are_in_points():
    values = [4.0] * 872 + [4.5] * 28
    values = np.array(values) + 0.01 * np.sin(np.arange(900))
    (d,) = drivers(frame_of(100 * np.exp(walk())), {YIELD: frame_of(values)})
    assert d.in_points
    assert d.change == pytest.approx(0.5, abs=0.03)


def test_missing_or_short_markets_are_left_out():
    own = frame_of(100 * np.exp(walk()))
    assert drivers(own, {}) == []
    assert drivers(own, {VIX: frame_of([20.0, 21.0, 22.0])}) == []


# Fair value ------------------------------------------------------------------------


def company(**changes):
    fields = {
        "symbol": "X",
        "source": "fake",
        "as_of": CLOSE,
        "fetched_at": CLOSE,
        "delayed": True,
        "eps": 5.0,
        "book_value": 25.0,
        "last_year_end": date(2025, 12, 31),
        "yearly_eps": [(date(2025, 12, 31), 5.0), (date(2024, 12, 31), 4.5), (date(2023, 12, 31), 4)],
        "this_year": EpsEstimate(low=5, average=5.5, high=6),
        "next_year": EpsEstimate(low=5.5, average=6.05, high=6.6),
        "targets": PriceTargets(low=80, average=110, high=140, analysts=12),
    }  # fmt: skip
    return Fundamentals(**(fields | changes))


def closes(n=1500, price=100.0):
    return make_bars([price] * n).df()["close"]


def value(f, price=100.0, bond_yield=0.045, beta=1.0):
    return fair_value(f, closes(), price, bond_yield, beta, date(2026, 12, 17), CONFIG)


def by_name(v):
    return {e.name: e for e in v.estimates}


def test_steady_growth_matches_the_textbook_formula():
    # With one growth rate throughout, value = earnings × (1 − g ÷ return) ÷ (rate − g).
    assert earnings_value(10, 0.03, 0.2, 0.09, 0.03) == pytest.approx(10 * 0.85 / 0.06)


def test_higher_yield_means_lower_value():
    low, high = (by_name(value(company(), bond_yield=y))["Future earnings"] for y in (0.03, 0.06))
    assert low.middle > high.middle
    assert high.low < high.middle < high.high


def test_next_twelve_months_blend_two_years():
    halfway = next_year_earnings(company(), date(2026, 7, 2))
    assert halfway[1] == pytest.approx((5.5 + 6.05) / 2, abs=0.01)
    assert next_year_earnings(company(), date(2026, 12, 31))[1] == pytest.approx(6.05)


def test_usual_pe_uses_average_price_over_each_year():
    assert yearly_pe(company(), closes()) == pytest.approx([20, 100 / 4.5, 25])
    assert by_name(value(company()))["Its own usual P/E"].middle == pytest.approx(5 * 100 / 4.5)


def test_headline_is_the_middle_method():
    v = value(company())
    assert len(v.estimates) == 3
    assert v.middle == sorted(e.middle for e in v.estimates)[1]


def test_implied_growth_gives_back_todays_price():
    cheap, dear = value(company(), price=60), value(company(), price=120)
    assert cheap.implied_growth < dear.implied_growth
    assert value(company(), price=5000).implied_growth is None


def test_methods_without_data_are_skipped_not_guessed():
    v = value(company(targets=None, yearly_eps=[], this_year=None))
    assert v.estimates == []
    assert len(v.skipped) == 3
    assert value(company(), bond_yield=None).skipped == [
        "Future earnings: needs the 10-year yield and beta"
    ]
    losses = company(eps=-1.0, next_year=EpsEstimate(low=-3, average=-2, high=-1))
    assert list(by_name(value(losses))) == ["Analyst targets"]


def test_peak_earnings_are_flagged():
    assert any("peak" in w for w in value(company(eps=12.0)).warnings)
    assert any("recover" in w for w in value(company(eps=1.0)).warnings)


# Yahoo -----------------------------------------------------------------------------


class Ticker:
    def __init__(self, **info):
        self.info = {
            "quoteType": "EQUITY",
            "currency": "USD",
            "financialCurrency": "USD",
            "trailingEps": 5.0,
            "bookValue": 20.0,
            "lastFiscalYearEnd": datetime(2025, 12, 31, tzinfo=UTC).timestamp(),
            "targetLowPrice": 80,
            "targetMeanPrice": 110,
            "targetHighPrice": 140,
            "numberOfAnalystOpinions": 12,
        } | info
        self.earnings_estimate = pd.DataFrame(
            {"avg": [5.5, 6.0], "low": [5.0, np.nan], "high": [6.0, 7.0], "currency": "USD"},
            index=["0y", "+1y"],
        )
        self.income_stmt = pd.DataFrame(
            {pd.Timestamp("2025-12-31"): [5.0], pd.Timestamp("2024-12-31"): [np.nan]},
            index=["Diluted EPS"],
        )


def yahoo(ticker):
    return YahooProvider(lambda f: f(), 60, 7, ticker=lambda s: ticker, now=lambda: NOW)


def test_yahoo_figures_keep_blanks_blank():
    f = yahoo(Ticker()).fundamentals("X")
    assert (f.eps, f.book_value, f.last_year_end) == (5, 20, date(2025, 12, 31))
    assert f.yearly_eps == [(date(2025, 12, 31), 5.0)]
    assert f.this_year.average == 5.5
    assert f.next_year is None
    assert f.targets.analysts == 12


def test_a_fund_has_no_fair_value():
    assert yahoo(Ticker(quoteType="ETF")).fundamentals("SPY").not_applicable


def test_mixed_currencies_are_refused():
    with pytest.raises(NoData, match="reports in TWD"):
        yahoo(Ticker(financialCurrency="TWD")).fundamentals("TSM")


# The whole report ------------------------------------------------------------------


@pytest.fixture
def analyse(settings, database):
    def run(now=NOW, **answers):
        time = Time(now)
        vendors = {
            "yfinance": FakeVendor("yfinance", time, **answers),
            "finnhub": FakeVendor("finnhub", time),
        }
        market = MarketData(settings, database, vendors, now=time)
        return Analyst(settings, market, database, now=time).analyse("NVDA")

    return run


def test_the_score_is_untouched_by_the_new_sections(analyse, database):
    plain = analyse(**healthy())
    with database.connect() as db:
        db.execute("DELETE FROM cache")
    cheap = analyse(**healthy(fundamentals=company(eps=50.0)))
    assert plain.outlook.value is None
    assert cheap.outlook.value is not None
    assert plain.overall == cheap.overall


def test_report_has_the_new_sections(analyse, settings):
    text = report(analyse(**healthy(fundamentals=company())), settings)
    for title in ("9. Support", "10. Market backdrop", "11. Fair value"):
        assert f"## {title}" in text
    assert "Price now" in text
    assert "Likely range" in text
    assert "no more often than random" in text


def test_missing_figures_are_said_to_be_missing(analyse, settings):
    text = report(analyse(**healthy()), settings)
    assert "company figures are missing" in text
    assert "**MISSING** fundamentals" in text


def test_a_halted_ticker_gets_no_levels(analyse, settings):
    a = analyse(now=CLOSE + timedelta(days=12), **healthy(fundamentals=company()))
    assert a.outlook is None
    assert "no recent trading" in report(a, settings)


def test_every_market_has_a_readable_name():
    assert len(set(NAMES.values())) == len(NAMES) == 5
