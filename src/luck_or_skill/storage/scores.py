"""One saved score per ticker and trading day, for the change column and the report card."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, fields
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pandas as pd

from luck_or_skill.config import Config, market_of
from luck_or_skill.data.cache import Database

RULES = "0.1"  # the version of SCORING.md; raise it when a rule changes
OPENS = {
    "us": (time(9, 30), ZoneInfo("America/New_York")),
    "sgx": (time(9, 0), ZoneInfo("Asia/Singapore")),
}


@dataclass(frozen=True)
class DailyScore:
    symbol: str
    session: date  # the daily bar it was based on
    as_of: datetime
    overall: float
    rules_overall: float  # without the AI adjustment
    technical: float
    volume_pressure: float
    options: float
    news: float
    risk: float | None
    confidence: str
    missing: str  # factor names, comma-separated


class ScoreHistory:
    def __init__(self, database: Database, config: Config):
        self._database = database
        # Scores made with other settings are never compared with each other.
        settings = [config.scoring, config.options, config.news]
        text = "".join(part.model_dump_json() for part in settings)
        self._version = f"{RULES}-{hashlib.sha256(text.encode()).hexdigest()[:8]}"

    def save(self, score: DailyScore) -> None:
        """The last score before the next session opens is kept.

        A later one could include news from that session, so it is marked late and never replaces
        an earlier one.
        """
        late = score.as_of >= next_open(score.symbol, score.session)
        on_conflict = (
            "NOTHING"
            if late
            else "UPDATE SET as_of=excluded.as_of, overall=excluded.overall, "
            "rules_overall=excluded.rules_overall, technical=excluded.technical, "
            "volume_pressure=excluded.volume_pressure, options=excluded.options, "
            "news=excluded.news, risk=excluded.risk, confidence=excluded.confidence, "
            "missing=excluded.missing, late=0 WHERE excluded.as_of >= daily_scores.as_of"
        )
        with self._database.connect() as db:
            db.execute(
                "INSERT INTO daily_scores VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
                f"ON CONFLICT (symbol, session, version) DO {on_conflict}",
                (
                    score.symbol,
                    score.session.isoformat(),
                    self._version,
                    score.as_of.timestamp(),
                    score.overall,
                    score.rules_overall,
                    score.technical,
                    score.volume_pressure,
                    score.options,
                    score.news,
                    score.risk,
                    score.confidence,
                    score.missing,
                    late,
                ),
            )

    def all(self, symbols: list[str]) -> tuple[pd.DataFrame, int]:
        """(saved scores, how many late ones were left out).

        A late score may already know the next day's news, so testing it would be cheating.
        """
        columns = [f.name for f in fields(DailyScore)]
        marks = ", ".join("?" * len(symbols))
        with self._database.connect() as db:
            rows = db.execute(
                f"SELECT {', '.join(columns)}, late FROM daily_scores "
                f"WHERE version=? AND symbol IN ({marks}) ORDER BY symbol, session",
                (self._version, *symbols),
            ).fetchall()
        frame = pd.DataFrame(rows, columns=[*columns, "late"])
        frame["session"] = [date.fromisoformat(day) for day in frame["session"]]
        on_time = frame[frame["late"] == 0].drop(columns="late")
        return on_time, len(frame) - len(on_time)

    def before(self, symbol: str, session: date) -> tuple[date, float] | None:
        """(day, overall score) of the latest saved score from an earlier session."""
        with self._database.connect() as db:
            row = db.execute(
                "SELECT session, overall FROM daily_scores "
                "WHERE symbol=? AND version=? AND session<? ORDER BY session DESC LIMIT 1",
                (symbol, self._version, session.isoformat()),
            ).fetchone()
        return (date.fromisoformat(row[0]), row[1]) if row else None


def next_open(symbol: str, session: date) -> datetime:
    """The next weekday's opening bell. Holidays are ignored, which only errs towards "late"."""
    day = session + timedelta(days=1)
    while day.weekday() >= 5:
        day += timedelta(days=1)
    opens, zone = OPENS[market_of(symbol)]
    return datetime.combine(day, opens, zone)
