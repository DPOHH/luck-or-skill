"""Partial backfill: past Technical and Volume scores, worked out from historical daily bars.

Past options and news aren't available for free, so these are kept apart from the live scores.
"""

from __future__ import annotations

import os
from collections.abc import Callable
from concurrent.futures import Executor, ProcessPoolExecutor, as_completed
from datetime import date, timedelta

import pandas as pd

from luck_or_skill.data.cache import Database
from luck_or_skill.indicators.trend import MIN_BARS, trend
from luck_or_skill.indicators.volume import volume_metrics
from luck_or_skill.scoring import factors as rules
from luck_or_skill.storage.scores import RULES

# Enough earlier bars for the slowest average to settle: scores match those from full history.
WINDOW = 1000
DAYS_PER_JOB = 50

Row = tuple[date, float | None, float | None]  # session, technical, volume & pressure


class BackfillStore:
    def __init__(self, database: Database):
        self._database = database

    def save(self, symbol: str, rows: list[Row]) -> None:
        with self._database.connect() as db:
            db.execute("BEGIN")
            db.executemany(
                "INSERT OR REPLACE INTO backfill_scores VALUES (?, ?, ?, ?, ?)",
                [(symbol, day.isoformat(), RULES, *scores) for day, *scores in rows],
            )
            db.execute("COMMIT")

    def load(self, symbols: list[str]) -> pd.DataFrame:
        """Days without both scores are left out."""
        marks = ", ".join("?" * len(symbols))
        with self._database.connect() as db:
            rows = db.execute(
                "SELECT symbol, session, technical, volume_pressure FROM backfill_scores "
                f"WHERE version=? AND symbol IN ({marks}) AND technical IS NOT NULL "
                "AND volume_pressure IS NOT NULL ORDER BY symbol, session",
                (RULES, *symbols),
            ).fetchall()
        frame = pd.DataFrame(rows, columns=["symbol", "session", "technical", "volume_pressure"])
        frame["session"] = [date.fromisoformat(day) for day in frame["session"]]
        return frame

    def sessions(self, symbol: str) -> set[date]:
        with self._database.connect() as db:
            rows = db.execute(
                "SELECT session FROM backfill_scores WHERE version=? AND symbol=?", (RULES, symbol)
            ).fetchall()
        return {date.fromisoformat(day) for (day,) in rows}


def score_days(frame: pd.DataFrame, ends: list[int]) -> list[Row]:
    """Score each day with the live rules, showing them only the bars up to that day."""
    rows = []
    for end in ends:
        known = frame.iloc[max(0, end + 1 - WINDOW) : end + 1]
        technical = rules.technical(trend(known), 0)
        volume = rules.volume_pressure(volume_metrics(known), 0)
        scores = (None if f.missing else f.score for f in (technical, volume))
        rows.append((frame.index[end].date(), *scores))
    return rows


def backfill(
    frames: dict[str, pd.DataFrame],
    store: BackfillStore,
    years: int,
    progress: Callable[[int, int], None] = lambda done, total: None,
    pool: Callable[[], Executor] | None = None,
) -> int:
    """Score every past day not saved yet. Safe to stop and run again. Returns the days added."""
    jobs = []
    for symbol, frame in frames.items():
        if frame.empty:
            continue
        done = store.sessions(symbol)
        first = frame.index[-1].date() - timedelta(days=round(years * 365.25))
        todo = [
            i
            for i in range(MIN_BARS - 1, len(frame))
            if (day := frame.index[i].date()) >= first and day not in done
        ]
        for start in range(0, len(todo), DAYS_PER_JOB):
            ends = todo[start : start + DAYS_PER_JOB]
            offset = max(0, ends[0] + 1 - WINDOW)
            part = frame.iloc[offset : ends[-1] + 1]
            jobs.append((symbol, part, [end - offset for end in ends]))
    total, finished = sum(len(ends) for *_, ends in jobs), 0
    if not jobs:
        return 0
    with (pool or _processes)() as workers:
        waiting = {workers.submit(score_days, part, ends): symbol for symbol, part, ends in jobs}
        for job in as_completed(waiting):
            rows = job.result()
            store.save(waiting[job], rows)
            finished += len(rows)
            progress(finished, total)
    return total


def _processes() -> Executor:
    """Half the processor, so the computer stays usable."""
    return ProcessPoolExecutor(max_workers=max(1, (os.cpu_count() or 2) // 2))
