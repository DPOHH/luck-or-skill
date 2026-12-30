"""Rate limits and retries. Limits live in SQLite, so every process shares one allowance."""

from __future__ import annotations

import random
import time
from collections.abc import Callable

from luck_or_skill.config import Backoff, RateLimit
from luck_or_skill.data.base import RateLimited, Transient
from luck_or_skill.data.cache import Database


class AllowanceUsedUp(Transient):
    """The free allowance is spent and waiting would take too long."""


class Cooling(Transient):
    """The vendor failed repeatedly a moment ago, so we leave it alone for a while."""


class RateLimiter:
    MAX_WAIT = 65.0  # long enough for a per-minute limit, never for a per-day one

    def __init__(
        self,
        database: Database,
        limits: dict[str, RateLimit],
        clock: Callable[[], float] = time.time,
        sleep: Callable[[float], None] = time.sleep,
    ):
        self._database = database
        self._limits = limits
        self._clock = clock
        self._sleep = sleep

    def acquire(self, vendor: str) -> None:
        """Wait until a call is allowed, then record it."""
        limit = self._limits.get(vendor)
        windows = limit.windows() if limit else []
        if not windows:
            return
        while (wait := self._try(vendor, windows)) > 0:
            if wait > self.MAX_WAIT:
                raise AllowanceUsedUp(f"{vendor}: free allowance used up, try again later")
            self._sleep(wait)

    def _try(self, vendor: str, windows: list[tuple[int, int]]) -> float:
        """Record the call and return 0, or return how many seconds to wait."""
        with self._database.connect() as db:
            db.execute("BEGIN IMMEDIATE")  # one process at a time
            now = self._clock()
            wait = 0.0
            for seconds, allowed in windows:
                # The call that must age out of this window before another fits.
                row = db.execute(
                    "SELECT at FROM vendor_calls WHERE vendor=? AND at>? "
                    "ORDER BY at DESC LIMIT 1 OFFSET ?",
                    (vendor, now - seconds, allowed - 1),
                ).fetchone()
                if row:
                    wait = max(wait, row[0] + seconds - now + 0.01)
            if wait <= 0:
                longest = max(seconds for seconds, _ in windows)
                db.execute(
                    "DELETE FROM vendor_calls WHERE vendor=? AND at<?", (vendor, now - longest)
                )
                db.execute("INSERT INTO vendor_calls VALUES (?, ?)", (vendor, now))
            db.execute("COMMIT")
        return wait

    def start_cooldown(self, vendor: str, seconds: float) -> None:
        with self._database.connect() as db:
            db.execute(
                "INSERT OR REPLACE INTO vendor_cooldown VALUES (?, ?)",
                (vendor, self._clock() + seconds),
            )

    def check_cooldown(self, vendor: str) -> None:
        with self._database.connect() as db:
            row = db.execute(
                "SELECT until FROM vendor_cooldown WHERE vendor=?", (vendor,)
            ).fetchone()
        if row and row[0] > self._clock():
            raise Cooling(f"{vendor}: paused after repeated errors")


class Caller:
    """Runs one vendor request: rate limit first, then exponential backoff on trouble."""

    def __init__(
        self,
        limiter: RateLimiter,
        backoff: Backoff,
        sleep: Callable[[float], None] = time.sleep,
        jitter: Callable[[], float] = random.random,
    ):
        self._limiter = limiter
        self._backoff = backoff
        self._sleep = sleep
        self._jitter = jitter

    def __call__[T](self, vendor: str, request: Callable[[], T]) -> T:
        self._limiter.check_cooldown(vendor)
        attempt = 0
        while True:
            self._limiter.acquire(vendor)
            try:
                return request()
            except Transient as error:
                if attempt >= self._backoff.max_retries:
                    self._limiter.start_cooldown(vendor, self._backoff.cooldown_seconds)
                    raise
                self._sleep(self._delay(attempt, error))
                attempt += 1

    def _delay(self, attempt: int, error: Transient) -> float:
        delay = self._backoff.base_seconds * 2**attempt * (1 + 0.25 * self._jitter())
        if isinstance(error, RateLimited) and error.retry_after:
            delay = max(delay, error.retry_after)
        return min(delay, self._backoff.max_seconds)
