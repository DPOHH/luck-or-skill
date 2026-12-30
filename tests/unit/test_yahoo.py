from datetime import UTC, date, datetime
from types import SimpleNamespace

import pandas as pd
import pytest
from yfinance.exceptions import YFPricesMissingError, YFRateLimitError

from luck_or_skill.data.base import NoData, ProviderError, RateLimited, Transient
from luck_or_skill.data.providers.yahoo import YahooProvider

NY = "America/New_York"
AFTER_CLOSE = datetime(2026, 12, 18, 10, tzinfo=UTC)


def daily(*closes, end="2026-12-17", zone=NY):
    index = pd.bdate_range(end=end, periods=len(closes), tz=zone)
    close = pd.Series(closes, index=index, dtype=float)
    return pd.DataFrame(
        {
            "Open": close,
            "High": close + 1,
            "Low": close - 1,
            "Close": close,
            "Adj Close": close * 0.9,
            "Volume": 100,
        }
    )


def meta(price=12.0, day="2026-12-17", **changes):
    return {
        "currency": "USD",
        "instrumentType": "EQUITY",
        "longName": "Test Corp",
        "exchangeTimezoneName": NY,
        "regularMarketPrice": price,
        "regularMarketTime": pd.Timestamp(f"{day} 16:00", tz=NY),
        "previousClose": 999.0,  # Yahoo's own field is unreliable and must be ignored
        "currentTradingPeriod": {"regular": {"end": pd.Timestamp(f"{day} 16:00", tz=NY)}},
    } | changes


def option_rows(bid=0.0, **changes):
    row = {
        "strike": 100.0,
        "lastPrice": 5.0,
        "lastTradeDate": pd.Timestamp("2026-12-17 20:59", tz="UTC"),
        "bid": bid,
        "ask": bid,
        "volume": 10.0,
        "openInterest": 20.0,
        "impliedVolatility": 0.00001,
    }
    return pd.DataFrame([row | changes])


class FakeTicker:
    def __init__(self, frame=None, info=None, expiries=(), chains=None, calendar=None, news=()):
        self._frame, self._meta = frame, info or meta()
        self.options, self._chains = expiries, chains or {}
        self.calendar, self._news = calendar or {}, news

    def history(self, **_):
        if isinstance(self._frame, Exception):
            raise self._frame
        return self._frame

    def get_history_metadata(self):
        return self._meta

    def option_chain(self, expiry):
        chain = self._chains[expiry]
        if isinstance(chain, Exception):
            raise chain
        return chain

    def get_news(self, count):
        return list(self._news)


def provider(ticker, now=AFTER_CLOSE):
    return YahooProvider(lambda f: f(), 60, 7, ticker=lambda _: ticker, now=lambda: now)


def chain(**changes):
    return SimpleNamespace(
        calls=option_rows(**changes),
        puts=option_rows(**changes),
        underlying={"regularMarketPrice": 101.0, "regularMarketTime": 1_797_627_600},
    )


def test_previous_close_comes_from_the_daily_bars():
    quote = provider(FakeTicker(daily(9, 10, 12))).quote("TEST")
    assert (quote.price, quote.previous_close) == (12, 10)
    assert quote.change_pct == pytest.approx(20)
    assert quote.delayed


def test_finished_day_is_complete():
    bars = provider(FakeTicker(daily(10, 11, 12))).history("TEST")
    assert bars.last_bar_complete
    assert bars.as_of == datetime(2026, 12, 17, 21, tzinfo=UTC)


@pytest.mark.parametrize(
    ("now", "complete"),
    [
        (datetime(2026, 12, 17, 18, tzinfo=UTC), False),  # mid-session
        (datetime(2026, 12, 17, 21, 10, tzinfo=UTC), False),  # closing auction still settling
        (datetime(2026, 12, 17, 21, 30, tzinfo=UTC), True),
    ],
)
def test_bar_counts_as_final_half_an_hour_after_the_close(now, complete):
    bars = provider(FakeTicker(daily(10, 11, 12)), now).history("TEST")
    assert bars.last_bar_complete is complete


def test_blank_bars_are_dropped_and_mentioned():
    frame = daily(10, 11, 12)
    frame.iloc[1, 3] = float("nan")
    bars = provider(FakeTicker(frame)).history("TEST")
    assert [b.close for b in bars.bars] == [10, 12]
    assert "1 incomplete bar" in bars.notes[0]


def test_halted_ticker_keeps_the_date_it_last_traded():
    frame = daily(10, 11, end="2026-11-20")
    bars = provider(FakeTicker(frame, meta(day="2026-12-17"))).history("TEST")
    assert bars.as_of.date() == date(2026, 11, 20)
    assert bars.last_bar_complete


def test_unknown_ticker():
    with pytest.raises(NoData):
        provider(FakeTicker(pd.DataFrame())).history("NOPE")


@pytest.mark.parametrize(
    ("raised", "expected"),
    [
        (YFRateLimitError(), RateLimited),
        (YFPricesMissingError("X", ""), NoData),
        (ConnectionError("reset"), Transient),
        (KeyError("chart"), ProviderError),
    ],
)
def test_yfinance_errors_become_ours(raised, expected):
    with pytest.raises(ProviderError) as caught:
        provider(FakeTicker(raised)).history("TEST")
    assert type(caught.value) is expected


def test_options_outside_trading_hours_are_marked_unusable():
    ticker = FakeTicker(expiries=("2026-12-31",), chains={"2026-12-31": chain(bid=0.0)})
    result = provider(ticker).options("TEST")
    assert not result.quotes_live
    assert "unusable" in result.notes[0]
    assert len(result.contracts) == 2


def test_options_in_trading_hours_have_live_quotes():
    ticker = FakeTicker(expiries=("2026-12-31",), chains={"2026-12-31": chain(bid=4.9)})
    assert provider(ticker).options("TEST").quotes_live


def test_blank_option_volume_stays_blank_not_zero():
    chains = {"2026-12-31": chain(volume=float("nan"))}
    result = provider(FakeTicker(expiries=("2026-12-31",), chains=chains)).options("TEST")
    assert result.contracts[0].volume is None


def test_far_expiries_are_skipped():
    chains = {"2026-12-31": chain()}
    result = provider(FakeTicker(expiries=("2026-12-31", "2027-06-18"), chains=chains)).options("T")
    assert result.expiries == [date(2026, 12, 31)]


def test_no_options_chain():
    with pytest.raises(NoData, match="no options chain"):
        provider(FakeTicker(expiries=())).options("TEST")


def test_partly_loaded_chain_says_so():
    chains = {"2026-12-24": chain(), "2026-12-31": KeyError("bad")}
    result = provider(FakeTicker(expiries=tuple(chains), chains=chains)).options("TEST")
    assert result.failed_expiries == [date(2026, 12, 31)]
    assert any("1 of 2 expiries" in note for note in result.notes)


def test_etf_has_no_earnings():
    ticker = FakeTicker(daily(10, 11), meta(instrumentType="ETF"))
    assert provider(ticker).earnings("SPY").not_applicable


def test_next_earnings_skips_past_dates():
    dates = {"Earnings Date": [date(2026, 11, 1), date(2027, 2, 24)]}
    ticker = FakeTicker(daily(10, 11), calendar=dates | {"Is Earnings Date Estimate": True})
    result = provider(ticker).earnings("TEST")
    assert result.next_date == date(2027, 2, 24)
    assert result.is_estimate


def test_news_keeps_only_the_last_week_and_safe_links():
    def entry(day, url="https://example.com/a"):
        return {
            "content": {
                "id": day,
                "title": f"Story {day}",
                "pubDate": f"{day}T01:00:00Z",
                "canonicalUrl": {"url": url},
                "provider": {"displayName": "Wire"},
            }
        }

    items = [entry("2026-12-09"), entry("2026-12-16"), entry("2026-12-17"), {"content": None}]
    items.append(entry("2026-12-18", url="javascript:alert(1)"))
    feed = provider(FakeTicker(news=items)).news("TEST")
    assert [i.id for i in feed.items] == ["2026-12-17", "2026-12-16"]
