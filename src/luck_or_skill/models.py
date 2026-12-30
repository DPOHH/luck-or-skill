"""Typed results. Every result carries its source, its as-of time and whether it is delayed."""

from __future__ import annotations

from datetime import UTC, date, datetime

import pandas as pd
from pydantic import AwareDatetime, BaseModel


def utcnow() -> datetime:
    return datetime.now(UTC)


class Result(BaseModel):
    symbol: str
    source: str
    as_of: AwareDatetime  # when the data describes the market
    fetched_at: AwareDatetime  # when we downloaded it
    delayed: bool
    stale: bool = False  # older than its cache limit, shown because every vendor failed
    notes: list[str] = []


class Match(BaseModel):
    """A ticker that fits what was typed in the search box."""

    symbol: str
    name: str
    kind: str  # "Share" or "Fund (ETF)"
    exchange: str


class Missing(BaseModel):
    """Data we could not get. Never replaced with a guess."""

    symbol: str
    kind: str
    reason: str


class Quote(Result):
    price: float
    previous_close: float | None = None
    currency: str | None = None

    @property
    def change_pct(self) -> float | None:
        if not self.previous_close:
            return None
        return (self.price / self.previous_close - 1) * 100


class Bar(BaseModel):
    t: AwareDatetime
    open: float
    high: float
    low: float
    close: float
    adj_close: float  # also adjusted for dividends; used only for returns
    volume: float


class Bars(Result):
    """Split-adjusted bars, oldest first."""

    interval: str
    timezone: str
    currency: str | None = None
    name: str | None = None
    instrument_type: str | None = None
    session_close: AwareDatetime | None = None  # end of the vendor's current session
    last_bar_complete: bool = True
    bars: list[Bar]

    def df(self, completed_only: bool = False) -> pd.DataFrame:
        rows = self.bars if self.last_bar_complete or not completed_only else self.bars[:-1]
        columns = ["t", "open", "high", "low", "close", "adj_close", "volume"]
        frame = pd.DataFrame([b.model_dump() for b in rows], columns=columns)
        frame["t"] = pd.to_datetime(frame["t"], utc=True).dt.tz_convert(self.timezone)
        return frame.set_index("t")


class Contract(BaseModel):
    expiry: date
    side: str  # "call" or "put"
    strike: float
    last_price: float | None = None
    last_trade: AwareDatetime | None = None
    bid: float | None = None
    ask: float | None = None
    volume: float | None = None  # None = not reported, which is not the same as 0
    open_interest: float | None = None
    vendor_iv: float | None = None


class OptionChain(Result):
    underlying_price: float | None = None
    expiries: list[date]
    failed_expiries: list[date] = []
    quotes_live: bool  # False when bids and asks are blank, usually because the market is shut
    contracts: list[Contract]


class NewsItem(BaseModel):
    id: str
    headline: str
    summary: str = ""
    publisher: str
    url: str
    published: AwareDatetime
    related: list[str] = []
    sentiment: float | None = None  # -1 to +1, only when the vendor supplies one


class NewsFeed(Result):
    lookback_days: int
    items: list[NewsItem]


class EpsEstimate(BaseModel):
    low: float
    average: float
    high: float


class PriceTargets(BaseModel):
    low: float
    average: float
    high: float
    analysts: int


class Fundamentals(Result):
    """Per-share figures in the currency of the share price."""

    eps: float | None = None  # past 12 months
    book_value: float | None = None
    last_year_end: date | None = None
    yearly_eps: list[tuple[date, float]] = []  # newest first
    this_year: EpsEstimate | None = None
    next_year: EpsEstimate | None = None
    targets: PriceTargets | None = None
    not_applicable: bool = False  # funds have no earnings of their own


Point = tuple[date, float]  # the first day of the period, and its figure


class EconomicData(Result):
    """One agency's series, oldest first. `symbol` is the agency."""

    series: dict[str, list[Point]]


class Release(BaseModel):
    name: str
    agency: str
    at: AwareDatetime


class ReleaseCalendar(Result):
    releases: list[Release]


class Earnings(Result):
    next_date: date | None = None
    is_estimate: bool = False
    not_applicable: bool = False  # ETFs have no earnings
