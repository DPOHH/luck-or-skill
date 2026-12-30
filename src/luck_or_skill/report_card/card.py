"""Puts the report card together. The command line and the dashboard both use this."""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from luck_or_skill.config import Settings
from luck_or_skill.data.cache import Database
from luck_or_skill.data.market import MarketData
from luck_or_skill.models import Bars, Missing
from luck_or_skill.pipeline import BENCHMARK
from luck_or_skill.report_card.backfill import BackfillStore
from luck_or_skill.report_card.results import (
    HORIZONS,
    Result,
    later_returns,
    partial_score,
    summarise,
    with_returns,
)
from luck_or_skill.storage.scores import ScoreHistory
from luck_or_skill.storage.watchlist import Watchlist

LIVE, PARTIAL = "Live scores", "Partial backfill"
EVERYTHING = "All except SPY"
LIVE_SCORES = {
    "Overall": "overall",
    "Overall without AI": "rules_overall",
    "Technical": "technical",
    "Volume & Pressure": "volume_pressure",
    "Options": "options",
    "News": "news",
}
PARTIAL_SCORES = {
    "Technical + Volume": "partial",
    "Technical": "technical",
    "Volume & Pressure": "volume_pressure",
}


@dataclass
class ReportCard:
    samples: dict[str, pd.DataFrame]  # by kind: LIVE or PARTIAL
    late: int  # live scores left out because they were made after the next open
    bars: dict[str, Bars]
    missing: list[Missing]
    settings: Settings

    def results(self, kind: str, score: str, ticker: str) -> list[Result]:
        samples = self.chosen(kind, ticker)
        if samples.empty:
            return []
        column = (LIVE_SCORES if kind == LIVE else PARTIAL_SCORES)[score]
        values = samples[column]
        if kind == LIVE and column in ("technical", "volume_pressure", "options", "news"):
            # A missing factor is saved as 5, which says nothing about how well it works.
            absent = [column in names.split(",") for names in samples["missing"]]
            values = values.mask(absent)
        # SPY can't be compared with itself, so on its own it shows plain returns.
        compare = "return" if ticker == BENCHMARK else "vs"
        buckets = self.settings.config.scoring.buckets
        return [r for n in HORIZONS for r in summarise(samples, values, buckets, n, compare)]

    def chosen(self, kind: str, ticker: str) -> pd.DataFrame:
        samples = self.samples[kind]
        if samples.empty:
            return samples
        wanted = samples["symbol"]
        wanted = wanted != BENCHMARK if ticker == EVERYTHING else wanted == ticker
        return samples[wanted]


def histories(watchlist: list[str], market: MarketData) -> tuple[dict[str, Bars], list[Missing]]:
    """Daily bars for the watchlist, and SPY for comparison."""
    symbols = dict.fromkeys([*watchlist, BENCHMARK])
    found = {symbol: market.history(symbol) for symbol in symbols}
    return (
        {s: b for s, b in found.items() if isinstance(b, Bars)},
        [b for b in found.values() if isinstance(b, Missing)],
    )


def build(settings: Settings, database: Database, market: MarketData) -> ReportCard:
    config = settings.config
    watchlist = Watchlist(database, config.watchlist).symbols()
    bars, missing = histories(watchlist, market)
    frames = {symbol: b.df(completed_only=True) for symbol, b in bars.items()}
    benchmark = frames.get(BENCHMARK)
    if benchmark is not None and benchmark.empty:
        benchmark = None
    returns = {s: later_returns(f, benchmark) for s, f in frames.items() if not f.empty}
    for frame in returns.values():
        for n in HORIZONS:
            if benchmark is None:
                frame[f"vs_{n}"] = float("nan")
    live, late = ScoreHistory(database, config).all(watchlist)
    past = BackfillStore(database).load(watchlist)
    past["partial"] = partial_score(past, config.scoring.weights)
    return ReportCard(
        samples={LIVE: with_returns(live, returns), PARTIAL: with_returns(past, returns)},
        late=late,
        bars=bars,
        missing=missing,
        settings=settings,
    )
