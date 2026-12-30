"""The watchlist: the starting list in config.yaml, plus whatever was added or removed since."""

from __future__ import annotations

import time

from luck_or_skill.config import normalise_symbol
from luck_or_skill.data.cache import Database

LIMIT = 25  # each ticker costs several requests to free services


class Watchlist:
    def __init__(self, database: Database, starting: list[str]):
        self._database = database
        self._starting = starting

    def symbols(self) -> list[str]:
        with self._database.connect() as db:
            rows = db.execute("SELECT symbol, kept FROM watchlist ORDER BY at, rowid").fetchall()
        removed = {symbol for symbol, kept in rows if not kept}
        added = [symbol for symbol, kept in rows if kept]
        return list(dict.fromkeys([*(s for s in self._starting if s not in removed), *added]))

    def add(self, symbol: str) -> None:
        symbol, now = normalise_symbol(symbol), self.symbols()
        if symbol in now:
            return
        if len(now) >= LIMIT:
            raise ValueError(f"The watchlist is full ({LIMIT} tickers). Remove one first.")
        self._set(symbol, True)

    def remove(self, symbol: str) -> None:
        symbol, now = normalise_symbol(symbol), self.symbols()
        if symbol not in now:
            raise ValueError(f"{symbol} isn't on the watchlist.")
        if len(now) == 1:
            raise ValueError("The watchlist needs at least one ticker.")
        self._set(symbol, False)

    def _set(self, symbol: str, kept: bool) -> None:
        with self._database.connect() as db:
            db.execute(
                "INSERT OR REPLACE INTO watchlist VALUES (?, ?, ?)", (symbol, kept, time.time())
            )
