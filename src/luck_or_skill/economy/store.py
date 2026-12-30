"""Saved copies of the official figures, refreshed as soon as new ones are due."""

from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from typing import Any

from pydantic import ValidationError

from luck_or_skill.config import Settings
from luck_or_skill.data.base import ProviderError
from luck_or_skill.data.cache import Cache, Database
from luck_or_skill.data.ratelimit import Caller, RateLimiter
from luck_or_skill.economy.agencies import Agencies
from luck_or_skill.economy.figures import Economy, build_economy
from luck_or_skill.models import EconomicData, Missing, NewsFeed, ReleaseCalendar, Result, utcnow

KIND = "economy"
SOURCES = ("bls", "bea", "nyfed", "treasury", "singstat")
JUST_OUT = timedelta(hours=1)  # an agency's data service can lag its announcement a little
JUST_OUT_REFRESH = timedelta(minutes=10)


class EconomyData:
    def __init__(
        self,
        settings: Settings,
        database: Database | None = None,
        agencies: Any = None,
        now: Callable[[], datetime] = utcnow,
    ):
        config = settings.config
        self._config = config.economy
        self._now = now
        database = database or Database(settings.database)
        self._cache = Cache(database)
        caller = Caller(RateLimiter(database, config.rate_limits), config.backoff)
        self._agencies = agencies or Agencies(caller, now)

    def economy(self) -> Economy:
        calendar = self._get(
            "calendar", ReleaseCalendar, self._config.calendar_refresh_hours * 3600
        )
        dates = calendar.releases if isinstance(calendar, ReleaseCalendar) else []

        def fetch(agency: str) -> EconomicData | Missing:
            releases = [r.at for r in dates if r.agency == agency]
            return self._get(agency, EconomicData, self._config.refresh_hours * 3600, releases)

        # Different agencies, so asking them at the same time breaks no limit.
        with ThreadPoolExecutor(len(SOURCES)) as pool:
            sources = list(pool.map(fetch, SOURCES))
        return build_economy(sources, calendar, self._now())

    def announcements(self) -> NewsFeed | Missing:
        return self._get("announcements", NewsFeed, self._config.news_refresh_minutes * 60)

    def _get(
        self,
        name: str,
        kind: type[Result],
        refresh_seconds: float,
        releases: list[datetime] | None = None,
    ) -> Any:
        saved, now = self._saved(name, kind), self._now()
        if saved and not refresh_due(saved.fetched_at, now, refresh_seconds, releases or []):
            return saved
        try:
            fetch = getattr(self._agencies, name)
            # An agency may answer "nothing new", so it is given the saved figures.
            result = fetch(saved) if kind is EconomicData else fetch()
        except ProviderError as error:
            problem = str(error)
        except (KeyError, ValueError, IndexError, TypeError, AttributeError):
            problem = f"{name}: the reply had an unexpected format"
        else:
            self._cache.put(KIND, name, name, result.fetched_at, result.model_dump_json())
            return result
        if saved and now - saved.fetched_at < timedelta(days=self._config.stale_limit_days):
            saved.stale = True
            saved.notes = [*saved.notes, problem]
            return saved
        return Missing(symbol=name, kind="official figures", reason=problem)

    def _saved(self, name: str, kind: type[Result]) -> Any:
        found = self._cache.get(KIND, name, name)
        if found is None:
            return None
        try:
            return kind.model_validate_json(found[1])
        except ValidationError:
            return None  # saved by an older version of this app


def refresh_due(
    fetched: datetime, now: datetime, refresh_seconds: float, releases: list[datetime]
) -> bool:
    """Straight after a scheduled release, again every 10 minutes for an hour, then as usual."""
    if any(fetched < at <= now for at in releases):
        return True
    if any(at <= now < at + JUST_OUT for at in releases):
        return now - fetched >= JUST_OUT_REFRESH
    return (now - fetched).total_seconds() >= refresh_seconds
