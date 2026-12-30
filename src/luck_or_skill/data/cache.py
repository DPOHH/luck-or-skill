"""SQLite storage shared by the CLI and the dashboard."""

from __future__ import annotations

import sqlite3
import zlib
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS cache (
    kind TEXT NOT NULL, symbol TEXT NOT NULL, vendor TEXT NOT NULL,
    fetched_at REAL NOT NULL, payload BLOB NOT NULL,
    PRIMARY KEY (kind, symbol, vendor)
);
CREATE TABLE IF NOT EXISTS vendor_calls (vendor TEXT NOT NULL, at REAL NOT NULL);
CREATE INDEX IF NOT EXISTS vendor_calls_at ON vendor_calls (vendor, at);
CREATE TABLE IF NOT EXISTS vendor_cooldown (vendor TEXT PRIMARY KEY, until REAL NOT NULL);
CREATE TABLE IF NOT EXISTS iv_history (
    symbol TEXT NOT NULL, session TEXT NOT NULL, iv REAL NOT NULL, as_of REAL NOT NULL,
    PRIMARY KEY (symbol, session)
);
CREATE TABLE IF NOT EXISTS daily_scores (
    symbol TEXT NOT NULL, session TEXT NOT NULL, version TEXT NOT NULL, as_of REAL NOT NULL,
    overall REAL NOT NULL, rules_overall REAL NOT NULL, technical REAL NOT NULL,
    volume_pressure REAL NOT NULL, options REAL NOT NULL, news REAL NOT NULL, risk REAL,
    confidence TEXT NOT NULL, missing TEXT NOT NULL, late INTEGER NOT NULL,
    PRIMARY KEY (symbol, session, version)
);
CREATE TABLE IF NOT EXISTS backfill_scores (
    symbol TEXT NOT NULL, session TEXT NOT NULL, version TEXT NOT NULL,
    technical REAL, volume_pressure REAL,
    PRIMARY KEY (symbol, session, version)
);
CREATE TABLE IF NOT EXISTS watchlist (
    symbol TEXT PRIMARY KEY, kept INTEGER NOT NULL, at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS sentiment (key TEXT PRIMARY KEY, score REAL NOT NULL);
"""


class Database:
    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript(SCHEMA)

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        """A short-lived connection, so threads and processes never share one."""
        db = sqlite3.connect(self.path, timeout=30, isolation_level=None)
        try:
            yield db
        finally:
            db.close()


class Cache:
    def __init__(self, database: Database):
        self._database = database

    def get(self, kind: str, symbol: str, vendor: str) -> tuple[datetime, str] | None:
        """(fetched_at, JSON) or None. Deciding whether it is fresh enough is the caller's job."""
        with self._database.connect() as db:
            row = db.execute(
                "SELECT fetched_at, payload FROM cache WHERE kind=? AND symbol=? AND vendor=?",
                (kind, symbol, vendor),
            ).fetchone()
        if row is None:
            return None
        return datetime.fromtimestamp(row[0], UTC), zlib.decompress(row[1]).decode()

    def put(self, kind: str, symbol: str, vendor: str, fetched_at: datetime, json: str) -> None:
        with self._database.connect() as db:
            db.execute(
                "INSERT OR REPLACE INTO cache VALUES (?, ?, ?, ?, ?)",
                (kind, symbol, vendor, fetched_at.timestamp(), zlib.compress(json.encode())),
            )
