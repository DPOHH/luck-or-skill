"""yfinance: free, delayed Yahoo data for personal use."""

from __future__ import annotations

import logging
import math
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pandas as pd
import yfinance as yf
from yfinance import exceptions as yf_errors

from luck_or_skill.config import normalise_symbol
from luck_or_skill.data.base import NoData, ProviderError, RateLimited, Transient
from luck_or_skill.models import (
    Bar,
    Bars,
    Contract,
    Earnings,
    EpsEstimate,
    Fundamentals,
    Match,
    NewsFeed,
    NewsItem,
    OptionChain,
    PriceTargets,
    Quote,
    utcnow,
)

yf.config.debug.hide_exceptions = False  # we want failures, not silent blanks
logging.getLogger("yfinance").setLevel(logging.CRITICAL)

# Closing auctions and late corrections land after the bell, so a bar counts as final only then.
NEWS_LIMIT = 200  # Yahoo sends fewer, about 130 for a busy ticker
NEWS_FEW = 50  # fewer than this means the ticker has no more
SETTLE = timedelta(minutes=30)
LIVE_QUOTE_SHARE = 0.25
KINDS = {"EQUITY": "Share", "ETF": "Fund (ETF)"}
EXCHANGES = {
    "NMS": "Nasdaq",
    "NGM": "Nasdaq",
    "NCM": "Nasdaq",
    "NYQ": "New York Stock Exchange",
    "ASE": "NYSE American",
    "PCX": "NYSE Arca",
    "BTS": "Cboe",
    "SES": "Singapore Exchange",
}
COLUMNS = {
    "Open": "open",
    "High": "high",
    "Low": "low",
    "Close": "close",
    "Adj Close": "adj_close",
    "Volume": "volume",
}


class YahooProvider:
    name = "yfinance"

    def __init__(
        self,
        call: Callable[[Callable[[], Any]], Any],
        max_days_to_expiry: int,
        news_lookback_days: int,
        ticker: Callable[[str], Any] = yf.Ticker,
        finder: Callable[..., Any] = yf.Search,
        now: Callable[[], datetime] = utcnow,
    ):
        self._call = call
        self._max_days = max_days_to_expiry
        self._lookback = news_lookback_days
        self._ticker = ticker
        self._finder = finder
        self._now = now

    def _ask(self, request: Callable[[], Any]) -> Any:
        return self._call(lambda: _translate(request))

    # Search -----------------------------------------------------------------

    def search(self, text: str) -> list[Match]:
        """US-listed and Singapore-listed shares and ETFs. Others can't be analysed here."""
        found = self._ask(
            lambda: (
                self._finder(
                    text, max_results=15, news_count=0, lists_count=0, enable_fuzzy_query=True
                ).quotes
            )
        )
        matches = {}
        for quote in found or []:
            kind = KINDS.get(quote.get("quoteType"))
            if kind is None or quote.get("exchange") not in EXCHANGES:
                continue
            try:
                symbol = normalise_symbol(quote["symbol"])
            except (KeyError, ValueError):
                continue
            name = quote.get("longname") or quote.get("shortname") or symbol
            matches[symbol] = Match(
                symbol=symbol, name=name, kind=kind, exchange=EXCHANGES[quote["exchange"]]
            )
        return list(matches.values())

    # Prices -----------------------------------------------------------------

    def history(self, symbol: str) -> Bars:
        return self._bars(symbol, period="max", interval="1d")

    def intraday(self, symbol: str) -> Bars:
        return self._bars(symbol, period="1d", interval="5m")

    def _bars(self, symbol: str, period: str, interval: str) -> Bars:
        frame, meta = self._fetch_bars(symbol, period, interval)
        now = self._now()
        zone = ZoneInfo(meta["exchangeTimezoneName"])
        notes = []

        dropped = int(frame.isna().any(axis=1).sum())
        if dropped:
            frame = frame.dropna()
            notes.append(f"{dropped} incomplete bar(s) from Yahoo ignored")
        if frame.empty:
            raise NoData(f"Yahoo has no prices for {symbol}")

        daily = interval == "1d"
        session = (meta.get("currentTradingPeriod") or {}).get("regular") or {}
        close = _utc(session.get("end"))
        last = frame.index[-1].to_pydatetime()
        last_day = last.astimezone(zone).date()
        in_session = bool(
            daily and close and last_day == close.astimezone(zone).date() and now < close + SETTLE
        )
        as_of = last
        if daily:
            # The daily bar is stamped midnight; the market time says how far it really runs.
            market_time = _utc(meta.get("regularMarketTime"))
            if market_time and market_time.astimezone(zone).date() == last_day:
                as_of = market_time

        return Bars(
            symbol=symbol,
            source=self.name,
            as_of=as_of,
            fetched_at=now,
            delayed=True,
            notes=notes,
            interval=interval,
            timezone=zone.key,
            currency=meta.get("currency"),
            name=meta.get("longName") or meta.get("shortName"),
            instrument_type=meta.get("instrumentType"),
            session_close=close,
            last_bar_complete=not in_session,
            bars=[
                Bar(t=t, open=o, high=h, low=lo, close=c, adj_close=a, volume=v)
                for t, o, h, lo, c, a, v in frame.itertuples()
            ],
        )

    def _fetch_bars(self, symbol: str, period: str, interval: str) -> tuple[pd.DataFrame, dict]:
        ticker = self._ticker(symbol)
        raw = self._ask(
            lambda: ticker.history(
                period=period, interval=interval, auto_adjust=False, actions=False, prepost=False
            )
        )
        if raw is None or raw.empty:
            raise NoData(f"Yahoo has no prices for {symbol}")
        if "Adj Close" not in raw:
            raw = raw.assign(**{"Adj Close": raw["Close"]})  # intraday bars have no dividends
        meta = self._ask(ticker.get_history_metadata)
        if not meta or "exchangeTimezoneName" not in meta:
            raise ProviderError(f"Yahoo sent no exchange details for {symbol}")
        return raw[list(COLUMNS)].rename(columns=COLUMNS), meta

    def quote(self, symbol: str) -> Quote:
        frame, meta = self._fetch_bars(symbol, period="5d", interval="1d")
        price, at = _number(meta.get("regularMarketPrice")), _utc(meta.get("regularMarketTime"))
        if not price or not at:
            raise NoData(f"Yahoo has no current price for {symbol}")
        # Yahoo's own "previous close" fields disagree with each other, so use the daily bars.
        today = at.astimezone(ZoneInfo(meta["exchangeTimezoneName"])).date()
        earlier = frame["close"].dropna()
        earlier = earlier[[t.date() < today for t in earlier.index]]
        return Quote(
            symbol=symbol,
            source=self.name,
            as_of=at,
            fetched_at=self._now(),
            delayed=True,
            price=price,
            previous_close=float(earlier.iloc[-1]) if len(earlier) else None,
            currency=meta.get("currency"),
        )

    # Options ----------------------------------------------------------------

    def options(self, symbol: str) -> OptionChain:
        ticker = self._ticker(symbol)
        listed = [date.fromisoformat(e) for e in self._ask(lambda: ticker.options) or ()]
        if not listed:
            raise NoData(f"no options chain for {symbol}")
        today = self._now().astimezone(ZoneInfo("America/New_York")).date()
        last_day = today + timedelta(days=self._max_days)
        wanted = [e for e in listed if today <= e <= last_day]
        if not wanted:
            raise NoData(f"{symbol} has no options expiring within {self._max_days} days")

        contracts: list[Contract] = []
        done: list[date] = []
        underlying: dict = {}
        failure: ProviderError | None = None
        for expiry in wanted:
            try:
                chain = self._ask(lambda e=expiry: ticker.option_chain(e.isoformat()))
            except ProviderError as error:
                failure = error
                if isinstance(error, Transient):
                    break  # the caller has already retried; don't hammer the vendor
                continue
            underlying = chain.underlying or underlying
            contracts += _contracts(expiry, "call", chain.calls)
            contracts += _contracts(expiry, "put", chain.puts)
            done.append(expiry)
        if not contracts:
            raise failure or NoData(f"no options chain for {symbol}")

        trades = [c.last_trade for c in contracts if c.last_trade]
        market_time = _utc(underlying.get("regularMarketTime"))
        live = sum(1 for c in contracts if c.bid) / len(contracts) >= LIVE_QUOTE_SHARE
        notes = []
        if not live:
            notes.append("Market closed: bids, asks and Yahoo's implied volatility are unusable")
        failed = [e for e in wanted if e not in done]
        if failed:
            notes.append(f"{len(failed)} of {len(wanted)} expiries could not be loaded")
        return OptionChain(
            symbol=symbol,
            source=self.name,
            as_of=market_time or max(trades, default=self._now()),
            fetched_at=self._now(),
            delayed=True,
            notes=notes,
            underlying_price=_number(underlying.get("regularMarketPrice")),
            expiries=done,
            failed_expiries=failed,
            quotes_live=live,
            contracts=contracts,
        )

    # News and earnings --------------------------------------------------------

    def news(self, symbol: str) -> NewsFeed:
        ticker = self._ticker(symbol)
        now = self._now()
        raw = self._ask(lambda: ticker.get_news(count=NEWS_LIMIT)) or []
        items = [item for entry in raw if (item := _news_item(entry))]
        items = [i for i in items if i.published >= now - timedelta(days=self._lookback)]
        items.sort(key=lambda i: i.published, reverse=True)
        cut_off = items and len(items) == len(raw) >= NEWS_FEW  # older ones may be missing
        return NewsFeed(
            symbol=symbol,
            source=self.name,
            as_of=now,
            fetched_at=now,
            delayed=True,
            lookback_days=self._lookback,
            items=items,
            notes=[
                (
                    f"Yahoo lists only its newest {len(raw)} headlines, back to "
                    f"{items[-1].published:%d %b %H:%M} UTC"
                )
            ]
            if cut_off
            else [],
        )

    def earnings(self, symbol: str) -> Earnings:
        _, meta = self._fetch_bars(symbol, period="5d", interval="1d")
        now = self._now()
        base = {
            "symbol": symbol,
            "source": self.name,
            "as_of": now,
            "fetched_at": now,
            "delayed": True,
        }
        if meta.get("instrumentType") == "ETF":
            return Earnings(**base, not_applicable=True)
        ticker = self._ticker(symbol)
        calendar = self._ask(lambda: ticker.calendar) or {}
        today = now.astimezone(ZoneInfo(meta["exchangeTimezoneName"])).date()
        upcoming = sorted(d for d in calendar.get("Earnings Date") or [] if d >= today)
        if not upcoming:
            raise NoData(f"Yahoo has no upcoming earnings date for {symbol}")
        return Earnings(
            **base,
            next_date=upcoming[0],
            is_estimate=bool(calendar.get("Is Earnings Date Estimate")),
        )

    def fundamentals(self, symbol: str) -> Fundamentals:
        ticker = self._ticker(symbol)
        info = self._ask(lambda: ticker.info) or {}
        now = self._now()
        base = {
            "symbol": symbol,
            "source": self.name,
            "as_of": now,
            "fetched_at": now,
            "delayed": True,
        }
        if info.get("quoteType") != "EQUITY":
            if not info.get("quoteType"):
                raise NoData(f"Yahoo has no company figures for {symbol}")
            return Fundamentals(**base, not_applicable=True)
        currency, reported = info.get("currency"), info.get("financialCurrency")
        if not currency or currency != reported:
            raise NoData(f"{symbol} reports in {reported}, but its shares trade in {currency}")
        estimates = self._ask(lambda: ticker.earnings_estimate)
        statement = self._ask(lambda: ticker.income_stmt)
        yearly = []
        if statement is not None and "Diluted EPS" in statement.index:
            yearly = [
                (d.date(), float(v)) for d, v in statement.loc["Diluted EPS"].dropna().items()
            ]
        year_end = _utc(info.get("lastFiscalYearEnd"))
        return Fundamentals(
            **base,
            eps=_number(info.get("trailingEps")),
            book_value=_number(info.get("bookValue")),
            last_year_end=year_end.date() if year_end else None,
            yearly_eps=sorted(yearly, reverse=True),
            this_year=_estimate(estimates, "0y", currency),
            next_year=_estimate(estimates, "+1y", currency),
            targets=_targets(info),
        )


def _estimate(frame: pd.DataFrame | None, period: str, currency: str) -> EpsEstimate | None:
    if frame is None or period not in frame.index:
        return None
    row = frame.loc[period]
    low, average, high = (_number(row.get(c)) for c in ("low", "avg", "high"))
    if None in (low, average, high) or row.get("currency", currency) != currency:
        return None
    return EpsEstimate(low=low, average=average, high=high)


def _targets(info: dict) -> PriceTargets | None:
    low, average, high = (_number(info.get(f"target{k}Price")) for k in ("Low", "Mean", "High"))
    if None in (low, average, high):
        return None
    count = int(info.get("numberOfAnalystOpinions") or 0)
    return PriceTargets(low=low, average=average, high=high, analysts=count)


def _translate(request: Callable[[], Any]) -> Any:
    """Run a yfinance call and turn its many error types into ours."""
    try:
        return request()
    except yf_errors.YFRateLimitError:
        raise RateLimited("Yahoo: too many requests") from None
    except yf_errors.YFTickerMissingError:
        raise NoData("Yahoo has no data for this ticker") from None
    except Exception as error:  # noqa: BLE001 - yfinance raises all sorts
        status = getattr(getattr(error, "response", None), "status_code", None)
        if status == 429:
            raise RateLimited("Yahoo: too many requests") from None
        if status == 404:
            raise NoData("Yahoo has no data for this ticker") from None
        if (status and status >= 500) or isinstance(error, OSError):
            raise Transient(f"Yahoo: connection problem ({type(error).__name__})") from None
        raise ProviderError(f"Yahoo: unexpected reply ({type(error).__name__})") from None


def _number(value: Any) -> float | None:
    """A float, or None when the vendor left it blank."""
    if value is None or pd.isna(value):
        return None
    number = float(value)
    return number if math.isfinite(number) else None


def _utc(value: Any) -> datetime | None:
    """Yahoo sends times as timestamps or as seconds since 1970."""
    if value is None or pd.isna(value):
        return None
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(value, UTC)
    stamp = pd.Timestamp(value)
    stamp = stamp.tz_localize("UTC") if stamp.tzinfo is None else stamp.tz_convert("UTC")
    return stamp.to_pydatetime()


def _contracts(expiry: date, side: str, frame: pd.DataFrame) -> list[Contract]:
    return [
        Contract(
            expiry=expiry,
            side=side,
            strike=float(row.strike),
            last_price=_number(row.lastPrice),
            last_trade=_utc(row.lastTradeDate),
            bid=_number(row.bid),
            ask=_number(row.ask),
            volume=_number(row.volume),
            open_interest=_number(row.openInterest),
            vendor_iv=_number(row.impliedVolatility),
        )
        for row in frame.itertuples()
    ]


def _news_item(entry: dict) -> NewsItem | None:
    content = entry.get("content") or {}
    links = [content.get("canonicalUrl") or {}, content.get("clickThroughUrl") or {}]
    url = next((u for link in links if (u := link.get("url") or "").startswith("http")), None)
    if not (content.get("title") and content.get("pubDate") and url):
        return None
    tickers = (content.get("finance") or {}).get("stockTickers") or []
    return NewsItem(
        id=str(content.get("id") or url),
        headline=content["title"].strip(),
        summary=(content.get("summary") or "").strip(),
        publisher=(content.get("provider") or {}).get("displayName") or "Unknown",
        url=url,
        published=content["pubDate"],
        related=[t["symbol"] for t in tickers if t.get("symbol")],
    )
