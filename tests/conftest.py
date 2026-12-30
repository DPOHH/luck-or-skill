"""Shared helpers. Tests never touch the network unless marked `live`."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from luck_or_skill.config import Settings, load_settings
from luck_or_skill.data.base import NoData
from luck_or_skill.data.cache import Database
from luck_or_skill.models import Bar, Bars

ROOT = Path(__file__).resolve().parents[1]


class Clock:
    """A clock that only moves when told to, or when something sleeps."""

    def __init__(self, start: float = 1_800_000_000.0):
        self.now = start
        self.slept: list[float] = []

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.now += seconds


class Time:
    def __init__(self, now: datetime):
        self.now = now

    def __call__(self):
        return self.now


class FakeVendor:
    """Answers with what it is given, and counts how often it was asked."""

    def __init__(self, name, time, **answers):
        self.name, self._time, self.answers, self.calls = name, time, answers, []

    def __getattr__(self, kind):
        if kind.startswith("_"):
            raise AttributeError(kind)

        def fetch(symbol):
            self.calls.append((kind, symbol))
            answer = self.answers.get(kind, NoData(f"{self.name}: nothing"))
            if isinstance(answer, Exception):
                raise answer
            return answer.model_copy(update={"symbol": symbol, "fetched_at": self._time()})

        return fetch


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def database(tmp_path: Path) -> Database:
    return Database(tmp_path / "test.db")


@pytest.fixture
def settings() -> Settings:
    """The real config.yaml, but never the real keys."""
    return Settings(load_settings(ROOT).config, ROOT, {})


def make_bars(
    closes: list[float],
    end: datetime = datetime(2026, 12, 17, 5, tzinfo=UTC),
    spread: float = 1.0,
    **changes,
) -> Bars:
    """Daily bars one calendar day apart. High and low sit `spread` either side of the close."""
    start = end - timedelta(days=len(closes) - 1)
    fields = {
        "symbol": "TEST",
        "source": "fake",
        "as_of": end,
        "fetched_at": end,
        "delayed": True,
        "interval": "1d",
        "timezone": "America/New_York",
        "bars": [
            Bar(
                t=start + timedelta(days=i),
                open=c,
                high=c + spread,
                low=c - spread,
                close=c,
                adj_close=c,
                volume=1000 + i,
            )
            for i, c in enumerate(closes)
        ],
    }
    return Bars(**(fields | changes))
