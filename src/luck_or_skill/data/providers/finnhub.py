"""Finnhub free tier: real-time US quotes and North American company news."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx

from luck_or_skill.data.base import NoData, NotConfigured, ProviderError, RateLimited, Transient
from luck_or_skill.models import NewsFeed, NewsItem, Quote, utcnow

BASE_URL = "https://finnhub.io/api/v1"


class FinnhubProvider:
    name = "finnhub"

    def __init__(
        self,
        call: Callable[[Callable[[], Any]], Any],
        key: str | None,
        news_lookback_days: int,
        transport: httpx.BaseTransport | None = None,
        now: Callable[[], datetime] = utcnow,
    ):
        if not key:
            raise NotConfigured("finnhub: FINNHUB_API_KEY is not set in .env")
        self._call = call
        self._lookback = news_lookback_days
        self._now = now
        # The key goes in a header, never the URL, so it can't end up in an error or a log.
        self._http = httpx.Client(
            base_url=BASE_URL, headers={"X-Finnhub-Token": key}, timeout=15, transport=transport
        )

    def _get(self, path: str, **params: str) -> Any:
        return self._call(lambda: self._request(path, params))

    def _request(self, path: str, params: dict[str, str]) -> Any:
        try:
            reply = self._http.get(path, params=params)
        except httpx.TransportError as error:
            raise Transient(f"Finnhub: connection problem ({type(error).__name__})") from None
        if reply.status_code == 429:
            raise RateLimited("Finnhub: too many requests", _seconds(reply.headers))
        if reply.status_code == 401:
            raise ProviderError("Finnhub rejected the key. Check FINNHUB_API_KEY in .env")
        if reply.status_code == 403:
            raise ProviderError("Finnhub: not included in the free plan")
        if reply.status_code >= 500:
            raise Transient(f"Finnhub: server error {reply.status_code}")
        if reply.status_code != 200:
            raise ProviderError(f"Finnhub: unexpected status {reply.status_code}")
        try:
            return reply.json()
        except ValueError:
            raise ProviderError("Finnhub: reply was not JSON") from None

    def quote(self, symbol: str) -> Quote:
        data = self._get("/quote", symbol=_finnhub_symbol(symbol))
        # Finnhub answers unknown tickers with zeros instead of an error.
        if not isinstance(data, dict) or not data.get("c") or not data.get("t"):
            raise NoData(f"Finnhub has no quote for {symbol}")
        return Quote(
            symbol=symbol,
            source=self.name,
            as_of=datetime.fromtimestamp(data["t"], UTC),
            fetched_at=self._now(),
            delayed=False,
            price=data["c"],
            previous_close=data.get("pc") or None,
            currency="USD",
        )

    def news(self, symbol: str) -> NewsFeed:
        now = self._now()
        start = now - timedelta(days=self._lookback)
        data = self._get(
            "/company-news",
            symbol=_finnhub_symbol(symbol),
            **{"from": start.date().isoformat(), "to": now.date().isoformat()},
        )
        if not isinstance(data, list):
            raise ProviderError("Finnhub: unexpected news format")
        items = [item for entry in data if (item := _news_item(entry)) and item.published >= start]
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


def _finnhub_symbol(symbol: str) -> str:
    return symbol.replace("-", ".")  # BRK-B is BRK.B at Finnhub


def _seconds(headers: httpx.Headers) -> float | None:
    try:
        return float(headers["retry-after"])
    except (KeyError, ValueError):
        return None


def _news_item(entry: dict) -> NewsItem | None:
    url = entry.get("url") or ""
    if not (entry.get("headline") and entry.get("datetime") and url.startswith("http")):
        return None
    return NewsItem(
        id=str(entry.get("id") or url),
        headline=entry["headline"].strip(),
        summary=(entry.get("summary") or "").strip(),
        publisher=entry.get("source") or "Unknown",
        url=url,
        published=datetime.fromtimestamp(entry["datetime"], UTC),
        related=[s for s in (entry.get("related") or "").split(",") if s],
    )
