"""One place to ask for data: cache first, then each vendor in order, then an older copy."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from functools import partial
from typing import Any

from pydantic import ValidationError

from luck_or_skill.config import PAID_VENDORS, Kind, Settings, market_of
from luck_or_skill.data.base import NotConfigured, ProviderError
from luck_or_skill.data.cache import Cache, Database
from luck_or_skill.data.providers.alphavantage import AlphaVantageProvider
from luck_or_skill.data.providers.finnhub import FinnhubProvider
from luck_or_skill.data.providers.yahoo import SETTLE, YahooProvider
from luck_or_skill.data.ratelimit import Caller, RateLimiter
from luck_or_skill.models import (
    Bars,
    Earnings,
    Fundamentals,
    Match,
    Missing,
    NewsFeed,
    OptionChain,
    Quote,
    Result,
    utcnow,
)

RESULT_TYPES: dict[Kind, type[Result]] = {
    "history": Bars,
    "quote": Quote,
    "intraday": Bars,
    "options": OptionChain,
    "news": NewsFeed,
    "earnings": Earnings,
    "fundamentals": Fundamentals,
}


class MarketData:
    def __init__(
        self,
        settings: Settings,
        database: Database | None = None,
        providers: dict[str, Any] | None = None,
        now: Callable[[], datetime] = utcnow,
    ):
        self._settings = settings
        self._config = settings.config
        self._now = now
        database = database or Database(settings.database)
        self._cache = Cache(database)
        limiter = RateLimiter(database, self._config.rate_limits)
        self._caller = Caller(limiter, self._config.backoff)
        self._providers = dict(providers or {})

    def history(self, symbol: str) -> Bars | Missing:
        return self.get("history", symbol)

    def intraday(self, symbol: str) -> Bars | Missing:
        return self.get("intraday", symbol)

    def quote(self, symbol: str) -> Quote | Missing:
        return self.get("quote", symbol)

    def options(self, symbol: str) -> OptionChain | Missing:
        return self.get("options", symbol)

    def news(self, symbol: str) -> NewsFeed | Missing:
        return self.get("news", symbol)

    def earnings(self, symbol: str) -> Earnings | Missing:
        return self.get("earnings", symbol)

    def fundamentals(self, symbol: str) -> Fundamentals | Missing:
        return self.get("fundamentals", symbol)

    def search(self, text: str) -> list[Match]:
        """Tickers this app can analyse whose name or symbol fits. Raises ProviderError."""
        return self._provider("yfinance").search(text)

    def get(self, kind: Kind, symbol: str) -> Any:
        market = market_of(symbol)
        vendors = getattr(getattr(self._config.providers, kind), market)
        if not vendors:
            return Missing(
                symbol=symbol, kind=kind, reason=f"not available for {market.upper()} tickers"
            )

        problems = []
        for vendor in vendors:
            try:
                provider = self._provider(vendor)
                result = self._cached(kind, symbol, vendor)
                if result is None:
                    result = getattr(provider, kind)(symbol)
                    self._cache.put(
                        kind, symbol, vendor, result.fetched_at, result.model_dump_json()
                    )
            except ProviderError as error:
                problems.append(str(error))
                continue
            result.notes = [*result.notes, *problems]
            return result

        for vendor in vendors:
            if result := self._cached(kind, symbol, vendor, stale=True):
                result.stale = True
                result.notes = [*result.notes, *problems]
                return result
        return Missing(symbol=symbol, kind=kind, reason="; ".join(problems))

    def _cached(self, kind: Kind, symbol: str, vendor: str, stale: bool = False) -> Any:
        found = self._cache.get(kind, symbol, vendor)
        if found is None:
            return None
        fetched_at, json = found
        limits = self._config.stale_limit_seconds if stale else self._config.cache_ttl_seconds
        now = self._now()
        if (now - fetched_at).total_seconds() >= getattr(limits, kind):
            return None
        try:
            result = RESULT_TYPES[kind].model_validate_json(json)
        except ValidationError:
            return None  # saved by an older version of this app
        if not stale and kind == "history" and result.session_close:
            final_at = result.session_close + SETTLE
            return None if fetched_at < final_at <= now else result  # a newer bar is final
        return result

    def _provider(self, vendor: str) -> Any:
        if vendor not in self._providers:
            self._providers[vendor] = self._build(vendor)
        return self._providers[vendor]

    def _build(self, vendor: str) -> Any:
        call = partial(self._caller, vendor)
        lookback = self._config.news.lookback_days
        if vendor == "yfinance":
            return YahooProvider(call, self._config.options.max_days_to_expiry, lookback)
        if vendor == "finnhub":
            return FinnhubProvider(call, self._settings.key("finnhub"), lookback)
        if vendor in PAID_VENDORS:
            if not getattr(self._config.providers.paid, vendor).enabled:
                raise NotConfigured(f"{vendor}: paid source, switched off in config.yaml")
            if vendor == "alphavantage":
                return AlphaVantageProvider(call, self._settings.key(vendor), lookback)
            raise NotConfigured(f"{vendor}: plug-in not built yet")
        raise NotConfigured(f"{vendor}: unknown source in config.yaml")
