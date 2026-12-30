"""Our own history of daily implied volatility, because no free source offers one."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime

from luck_or_skill.data.cache import Database

TRADING_YEAR = 252


@dataclass(frozen=True)
class IvRank:
    days: int  # sessions saved, including today
    needed: int
    rank: float | None  # 0 = lowest in the history, 100 = highest
    percentile: float | None  # share of earlier days that were lower

    @property
    def collecting(self) -> bool:
        return self.days < self.needed


class IvHistory:
    def __init__(self, database: Database):
        self._database = database

    def save(self, symbol: str, session: date, iv: float, as_of: datetime) -> None:
        """One value per session; a later reading from the same session replaces an earlier one."""
        with self._database.connect() as db:
            db.execute(
                "INSERT INTO iv_history VALUES (?, ?, ?, ?) ON CONFLICT (symbol, session) "
                "DO UPDATE SET iv=excluded.iv, as_of=excluded.as_of "
                "WHERE excluded.as_of >= iv_history.as_of",
                (symbol, session.isoformat(), iv, as_of.timestamp()),
            )

    def rank(self, symbol: str, session: date, iv: float, needed: int) -> IvRank:
        with self._database.connect() as db:
            rows = db.execute(
                "SELECT iv FROM iv_history WHERE symbol=? AND session<? "
                "ORDER BY session DESC LIMIT ?",
                (symbol, session.isoformat(), TRADING_YEAR - 1),
            ).fetchall()
        earlier = [row[0] for row in rows]
        days = len(earlier) + 1
        if days < needed:
            return IvRank(days, needed, None, None)
        low, high = min([*earlier, iv]), max([*earlier, iv])
        return IvRank(
            days,
            needed,
            rank=(iv - low) / (high - low) * 100 if high > low else None,
            percentile=sum(v < iv for v in earlier) / len(earlier) * 100 if earlier else None,
        )
