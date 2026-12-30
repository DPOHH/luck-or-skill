"""Alpha Vantage news with sentiment. A paid plan is needed, so it is off by default."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx

from luck_or_skill.data.base import NotConfigured, ProviderError, RateLimited, Transient
from luck_or_skill.models import NewsFeed, NewsItem, utcnow

URL = "https://www.alphavantage.co/query"


class AlphaVantageProvider:
    name = "alphavantage"

    def __init__(
        self,
        call: Callable[[Callable[[], Any]], Any],
        key: str | None,
        news_lookback_days: int,
        transport: httpx.BaseTransport | None = None,
        now: Callable[[], datetime] = utcnow,
    ):
        if not key:
            raise NotConfigured("alphavantage: ALPHAVANTAGE_API_KEY is not set in .env")
        self._call = call
        self._key = key
        self._lookback = news_lookback_days
        self._now = now
        self._http = httpx.Client(timeout=20, transport=transport)

    def news(self, symbol: str) -> NewsFeed:
        now = self._now()
        start = now - timedelta(days=self._lookback)
        data = self._call(lambda: self._request(symbol, start))
        items = [i for e in data["feed"] if (i := _item(e, symbol)) and i.published >= start]
        items.sort(key=lambda i: i.published, reverse=True)
        return NewsFeed(
            symbol=symbol,
            source=self.name,
            as_of=now,
            fetched_at=now,
            delayed=False,
            lookback_days=self._lookback,
            items=items,
        )

    def _request(self, symbol: str, start: datetime) -> dict:
        # This vendor only accepts the key in the URL, so errors must never include the URL.
        params = {
            "function": "NEWS_SENTIMENT",
            "tickers": symbol,
            "time_from": start.strftime("%Y%m%dT%H%M"),
            "limit": "200",
            "apikey": self._key,
        }
        try:
            reply = self._http.get(URL, params=params)
        except httpx.TransportError as error:
            raise Transient(f"Alpha Vantage: connection problem ({type(error).__name__})") from None
        if reply.status_code == 429:
            raise RateLimited("Alpha Vantage: too many requests")
        if reply.status_code >= 500:
            raise Transient(f"Alpha Vantage: server error {reply.status_code}")
        try:
            data = reply.json()
        except ValueError:
            raise ProviderError("Alpha Vantage: reply was not JSON") from None
        if not isinstance(data, dict) or not isinstance(data.get("feed"), list):
            # Limits and plan problems arrive as a normal reply with a message and no feed.
            raise ProviderError("Alpha Vantage: no news returned; check your plan and daily limit")
        return data


def _item(entry: dict, symbol: str) -> NewsItem | None:
    url = entry.get("url") or ""
    if not (entry.get("title") and entry.get("time_published") and url.startswith("http")):
        return None
    tickers = {t.get("ticker"): t for t in entry.get("ticker_sentiment") or []}
    try:
        published = datetime.strptime(entry["time_published"], "%Y%m%dT%H%M%S").replace(tzinfo=UTC)
        score = float(tickers[symbol]["ticker_sentiment_score"])
    except KeyError:
        score = None  # no figure for this ticker, so FinBERT scores it
    except ValueError:
        return None
    return NewsItem(
        id=url,
        headline=entry["title"].strip(),
        summary=(entry.get("summary") or "").strip(),
        publisher=entry.get("source") or "Unknown",
        url=url,
        published=published,
        related=[t for t in tickers if t],
        sentiment=None if score is None else min(max(score, -1.0), 1.0),
    )
