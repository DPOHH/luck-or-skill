from datetime import UTC, datetime, timedelta

import pytest
from conftest import FakeVendor, Time, make_bars

from luck_or_skill.data.base import Transient
from luck_or_skill.data.market import MarketData
from luck_or_skill.models import Bars, Missing, Quote

START = datetime(2026, 12, 17, 15, tzinfo=UTC)


def quote(price, source):
    return Quote(
        symbol="X", source=source, as_of=START, fetched_at=START, delayed=False, price=price
    )


@pytest.fixture
def time():
    return Time(START)


@pytest.fixture
def build(settings, database, time):
    def make(finnhub=None, yahoo=None):
        vendors = {
            "finnhub": FakeVendor("finnhub", time, **(finnhub or {})),
            "yfinance": FakeVendor("yfinance", time, **(yahoo or {})),
        }
        return MarketData(settings, database, vendors, now=time), vendors

    return make


def test_first_vendor_wins(build):
    market, vendors = build({"quote": quote(1, "finnhub")}, {"quote": quote(2, "yfinance")})
    assert market.quote("NVDA").source == "finnhub"
    assert vendors["yfinance"].calls == []


def test_falls_back_and_says_why(build):
    market, _ = build({"quote": Transient("finnhub is down")}, {"quote": quote(2, "yfinance")})
    result = market.quote("NVDA")
    assert result.source == "yfinance"
    assert "finnhub is down" in result.notes


def test_fallback_note_is_not_saved_in_the_cache(build):
    market, _ = build({"quote": Transient("finnhub is down")}, {"quote": quote(2, "yfinance")})
    market.quote("NVDA")
    assert market.quote("NVDA").notes == ["finnhub is down"]


def test_cache_is_used_until_its_limit(build, time):
    market, vendors = build({"quote": quote(1, "finnhub")})
    market.quote("NVDA")
    time.now += timedelta(seconds=59)
    market.quote("NVDA")
    assert len(vendors["finnhub"].calls) == 1
    time.now += timedelta(seconds=1)
    market.quote("NVDA")
    assert len(vendors["finnhub"].calls) == 2


def test_daily_bars_refresh_once_the_session_is_final(build, time):
    close = START + timedelta(hours=6)
    bars = make_bars([1.0, 2.0], session_close=close, last_bar_complete=False)
    market, vendors = build(yahoo={"history": bars})
    market.history("NVDA")
    time.now = close + timedelta(minutes=29)
    market.history("NVDA")
    assert len(vendors["yfinance"].calls) == 1
    time.now = close + timedelta(minutes=30)  # still inside the 12-hour limit
    market.history("NVDA")
    assert len(vendors["yfinance"].calls) == 2


def test_old_copy_is_shown_as_stale_when_every_vendor_fails(build, time):
    market, vendors = build({"quote": quote(1, "finnhub")})
    market.quote("NVDA")
    vendors["finnhub"].answers["quote"] = Transient("down")
    time.now += timedelta(hours=1)
    result = market.quote("NVDA")
    assert result.stale
    assert result.price == 1
    time.now += timedelta(days=1)
    assert isinstance(market.quote("NVDA"), Missing)


def test_everything_down_means_missing_never_a_guess(build):
    market, _ = build({"quote": Transient("a down")}, {"quote": Transient("b down")})
    result = market.quote("NVDA")
    assert isinstance(result, Missing)
    assert result.reason == "a down; b down"


def test_sgx_has_no_options_and_skips_finnhub(build):
    market, vendors = build(yahoo={"quote": quote(59.3, "yfinance")})
    assert "not available for SGX" in market.options("D05.SI").reason
    assert market.quote("D05.SI").source == "yfinance"
    assert vendors["finnhub"].calls == []


def test_paid_vendor_stays_off_unless_enabled(settings, database):
    config = settings.config.model_copy(deep=True)
    config.providers.news.us = ["alphavantage"]
    settings.config = config
    assert "switched off" in MarketData(settings, database).news("NVDA").reason


def test_bars_survive_the_cache(build):
    market, _ = build(yahoo={"history": make_bars([1.0, 2.0, 3.0])})
    first, second = market.history("NVDA"), market.history("NVDA")
    assert isinstance(second, Bars)
    assert first.df().equals(second.df())
