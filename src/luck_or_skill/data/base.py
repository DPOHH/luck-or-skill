"""What every data vendor must look like."""

from __future__ import annotations

from typing import Protocol

from luck_or_skill.models import Bars, Earnings, Fundamentals, NewsFeed, OptionChain, Quote


class ProviderError(Exception):
    """A vendor call failed. The message is shown to the user, so it must never contain a key."""


class Transient(ProviderError):
    """Worth retrying: network trouble or a vendor server error."""


class RateLimited(Transient):
    """HTTP 429."""

    def __init__(self, message: str, retry_after: float | None = None):
        super().__init__(message)
        self.retry_after = retry_after


class NoData(ProviderError):
    """The vendor answered but has nothing for this ticker. Retrying won't help."""


class NotConfigured(ProviderError):
    """Needs a key or isn't switched on."""


class Provider(Protocol):
    """Vendors implement only the methods for data they carry."""

    name: str

    def history(self, symbol: str) -> Bars: ...
    def intraday(self, symbol: str) -> Bars: ...
    def quote(self, symbol: str) -> Quote: ...
    def options(self, symbol: str) -> OptionChain: ...
    def news(self, symbol: str) -> NewsFeed: ...
    def earnings(self, symbol: str) -> Earnings: ...
    def fundamentals(self, symbol: str) -> Fundamentals: ...
