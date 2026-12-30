"""Whole reports from fake vendors, including the awkward cases."""

import re
from datetime import UTC, date, datetime, timedelta

import pytest
from conftest import FakeVendor, Time, make_bars
from test_options import CLOSE, chain, priced_chain
from typer.testing import CliRunner

from luck_or_skill.cli import app
from luck_or_skill.data.base import NoData, Transient
from luck_or_skill.data.market import MarketData
from luck_or_skill.models import Earnings, Quote
from luck_or_skill.pipeline import Analyst
from luck_or_skill.render.markdown import BANNER, report, scan_table

NOW = CLOSE + timedelta(hours=10)
PANELS = [
    "1. Price position",
    "2. Trend & momentum",
    "3. Volume",
    "4. Buying / selling pressure",
    "5. Options",
    "6. News",
    "7. Risk",
    "8. Bull case vs bear case",
]


def rising(n=600):
    return [50 + i * 0.1 + (i % 7) * 0.3 for i in range(n)]


def healthy(**changes):
    stamp = {"symbol": "X", "source": "yfinance", "as_of": CLOSE, "fetched_at": CLOSE}
    answers = {
        "history": make_bars(rising(), end=CLOSE),
        "quote": Quote(**stamp, delayed=True, price=111.0, previous_close=110.0, currency="USD"),
        "options": chain(priced_chain(lambda strike, days: 0.4)),
        "earnings": Earnings(**stamp, delayed=True, next_date=date(2027, 2, 24)),
    }
    return answers | changes


@pytest.fixture
def analyse(settings, database):
    def run(symbol="NVDA", now=NOW, **answers):
        time = Time(now)
        vendors = {
            "yfinance": FakeVendor("yfinance", time, **answers),
            "finnhub": FakeVendor("finnhub", time),
        }
        market = MarketData(settings, database, vendors, now=time)
        return Analyst(settings, market, database, now=time).analyse(symbol)

    return run


def by_key(analysis):
    return {f.key: f for f in analysis.factors}


def test_healthy_ticker_scores_everything_but_news(analyse, settings):
    a = analyse(**healthy())
    assert a.overall.missing == ["News"]
    assert by_key(a)["technical"].score > 5
    assert a.options.iv_30 == pytest.approx(0.4, abs=0.001)
    assert a.iv_rank.collecting
    text = report(a, settings)
    assert all(f"## {panel}" in text for panel in PANELS)


def test_everything_missing_is_a_flagged_neutral_five(analyse, settings):
    a = analyse()
    assert a.overall.score == 5
    assert len(a.overall.missing) == 4
    assert a.overall.confidence == "Low"
    text = report(a, settings)
    assert all(f"## {panel}" in text for panel in PANELS)
    assert text.count("MISSING, counted as neutral") == 4


def test_halted_ticker_is_not_scored_on_old_prices(analyse, settings):
    a = analyse(now=CLOSE + timedelta(days=12), **healthy())
    factors = by_key(a)
    for key in ("technical", "volume_pressure", "options"):
        assert factors[key].missing == "no trading for 12 days"
        assert factors[key].score == 5
    assert "may be halted or delisted" in report(a, settings)


def test_a_long_weekend_is_not_a_halt(analyse):
    a = analyse(now=CLOSE + timedelta(days=4, hours=12), **healthy())
    assert a.halted_days is None


def test_ticker_without_options(analyse, settings):
    a = analyse(**healthy(options=NoData("no options chain for X")))
    assert by_key(a)["options"].missing == "no options chain for X"
    assert by_key(a)["technical"].missing is None
    assert "no options chain" in report(a, settings)


def test_sgx_ticker(analyse, settings):
    bars = make_bars(rising(), end=CLOSE, timezone="Asia/Singapore", currency="SGD")
    a = analyse("D05.SI", **healthy(history=bars))
    factors = by_key(a)
    assert "not available for SGX" in factors["options"].missing
    assert factors["technical"].missing is None
    assert factors["volume_pressure"].missing is None
    assert a.risk.checks[1].points is not None  # beta vs SPY works across markets


def test_newly_listed_ticker(analyse, settings):
    a = analyse(**healthy(history=make_bars(rising(60), end=CLOSE)))
    factors = by_key(a)
    assert "fewer than 200" in factors["technical"].missing
    assert factors["volume_pressure"].missing is None
    assert "Not enough daily bars" in report(a, settings)


def test_brand_new_listing_with_one_bar(analyse, settings):
    a = analyse(**healthy(history=make_bars([10.0], end=CLOSE)))
    assert by_key(a)["volume_pressure"].missing
    assert report(a, settings)


def test_unfinished_day_does_not_move_the_score(analyse):
    closes = rising()
    finished = analyse(**healthy(history=make_bars(closes, end=CLOSE)))
    crash = make_bars([*closes, 1.0], end=CLOSE + timedelta(days=1), last_bar_complete=False)
    during = analyse("AAPL", **healthy(history=crash))
    assert during.overall.score == finished.overall.score
    assert during.scored_on == finished.scored_on


def test_price_feed_down_is_missing_not_zero(analyse, settings):
    a = analyse(**healthy(history=Transient("Yahoo is down"), quote=Transient("Yahoo is down")))
    assert a.price is None
    assert "Yahoo is down" in by_key(a)["technical"].missing
    assert report(a, settings)


def test_earnings_soon_lowers_confidence(analyse):
    soon = healthy()["earnings"].model_copy(update={"next_date": date(2026, 12, 22)})
    a = analyse(**healthy(earnings=soon))
    assert a.earnings_days == 4
    assert a.overall.confidence == "Low"
    assert "earnings in 4 days" in a.overall.confidence_reasons


def test_etf(analyse, settings):
    fund = healthy()["earnings"].model_copy(update={"next_date": None, "not_applicable": True})
    a = analyse("SPY", **healthy(earnings=fund))
    assert "none (ETF)" in report(a, settings)
    assert a.risk.checks[1].reading == "1.00"


def test_same_input_gives_the_same_report(analyse, settings):
    assert report(analyse(**healthy()), settings) == report(analyse(**healthy()), settings)


def test_scan_ranks_by_score_and_marks_missing_factors(analyse):
    good = analyse(**healthy())
    empty = analyse("AAPL", now=datetime(2026, 12, 18, 12, tzinfo=UTC))
    table = scan_table([empty, good])
    assert BANNER in table
    assert table.index("| NVDA") < table.index("| AAPL")
    assert "5.0*" in table


def test_output_never_tells_anyone_to_trade(analyse, settings):
    text = report(analyse(**healthy()), settings)
    assert BANNER in text
    for line in text.splitlines():
        if re.search(r"\b(buy|sell)\b", line, re.IGNORECASE):
            assert "not advice" in line


def test_cli_refuses_an_unsupported_ticker():
    result = CliRunner().invoke(app, ["report", "VOD.L"])
    assert result.exit_code != 0
    assert "not a supported ticker" in str(result.exception)
