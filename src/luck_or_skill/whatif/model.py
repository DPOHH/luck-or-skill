"""What if a figure moved? Finds past periods when it moved like that, and what markets did then.

This describes history. It is not a forecast, and it never touches a score.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

from luck_or_skill.economy.figures import Economy

HISTORY = Path(__file__).with_name("history.csv")
MARKET = "^GSPC"
OTHERS = {"^IXIC": "Nasdaq (tech-heavy)", "DX-Y.NYB": "US dollar", "^VIX": "VIX (nervousness)"}
COUNT = 15  # similar periods to look at
THIRD = COUNT // 3  # the worst and best third make the bear and bull cases
HORIZONS = (3, 6, 12)  # months
FAR = 1.0  # typical moves away; beyond this the matches are loose


@dataclass(frozen=True)
class Lever:
    key: str
    name: str
    low: float
    high: float
    step: float


LEVERS = {
    lever.key: lever
    for lever in (
        Lever("cpi", "Inflation (CPI)", -3, 16, 0.5),
        Lever("ppi", "Producer prices (PPI)", -7, 20, 0.5),
        Lever("gdp", "Economic growth (GDP)", -30, 35, 0.5),
        Lever("unemployment", "Unemployment", 2, 16, 0.5),
        Lever("fed", "Fed interest rate", 0, 20, 0.25),
        Lever("yield_10", "10-year Treasury yield", 0, 16, 0.25),
    )
}
# How much better a guess about the S&P 500 became by knowing this figure's move in advance, in %.
# Below zero means worse. From research/whatif_test.py.
TESTED = {
    3: {"cpi": -3, "ppi": -7, "gdp": 2, "unemployment": -5, "fed": -2, "yield_10": 5},
    6: {"cpi": 2, "ppi": -5, "gdp": 8, "unemployment": -2, "fed": 2, "yield_10": 6},
    12: {"cpi": 0, "ppi": -2, "gdp": 9, "unemployment": 1, "fed": -4, "yield_10": 7},
}
# First and last month of each US recession, from the National Bureau of Economic Research.
RECESSIONS = [
    ("1969-12", "1970-11"),
    ("1973-11", "1975-03"),
    ("1980-01", "1980-07"),
    ("1981-07", "1982-11"),
    ("1990-07", "1991-03"),
    ("2001-03", "2001-11"),
    ("2007-12", "2009-06"),
    ("2020-02", "2020-04"),
]


@dataclass(frozen=True)
class Episode:
    """One past period."""

    first: pd.Period
    last: pd.Period
    moves: dict[str, tuple[float, float]]  # figure: (start, end)
    market: float  # S&P 500, %, without dividends
    others: dict[str, float]
    recession: bool


@dataclass(frozen=True)
class Outcome:
    episodes: list[Episode]  # most similar first
    bear: float  # average of the worst third
    middle: float
    bull: float  # average of the best third
    up: int  # how many rose
    usual_bear: float  # the same for every period since 1962
    usual_middle: float
    usual_bull: float
    usual_up: float  # share of all periods that rose
    unseen: list[str]  # figures that never moved this far this fast
    loose: bool  # the closest periods aren't very alike

    @property
    def worst(self) -> list[Episode]:
        return sorted(self.episodes, key=lambda e: e.market)[:THIRD]

    @property
    def best(self) -> list[Episode]:
        return sorted(self.episodes, key=lambda e: e.market)[-THIRD:]


def month_end(frame: pd.DataFrame) -> pd.Series:
    """The last close of each finished month."""
    close = frame["close"]
    months = close.groupby(pd.PeriodIndex(close.index.date, freq="M")).last()
    return months.iloc[:-1]


def official_history(economy: Economy | None = None) -> pd.DataFrame:
    """Monthly figures since 1962, with newer months added from the live figures."""
    history = pd.read_csv(HISTORY, index_col=0)
    history.index = pd.PeriodIndex(history.index, freq="M")
    history = history[history.index >= "1962-01"]
    if economy is None:
        return history
    for key in LEVERS:
        figure = economy.get(key)
        if figure is None:
            continue
        known = history[key].last_valid_index()
        for day, value in figure.history:
            months = 3 if figure.rule.period == "quarter" else 1
            for i in range(months):
                month = pd.Period(day, "M") + i
                if month > known:  # later days of a month replace earlier ones
                    history.loc[month, key] = value
    return history.sort_index()


def current(economy: Economy) -> dict[str, float]:
    return {key: f.value for key in LEVERS if (f := economy.get(key))}


def moved(now: dict[str, float], then: dict[str, float]) -> dict[str, tuple[float, float]]:
    """Only the figures that were changed enough to matter."""
    return {
        key: (now[key], then[key])
        for key in LEVERS
        if key in now and key in then and abs(then[key] - now[key]) >= 0.05
    }


def similar(
    moves: dict[str, tuple[float, float]],
    months: int,
    history: pd.DataFrame,
    market: pd.Series,
    others: dict[str, pd.Series] | None = None,
) -> Outcome | None:
    """None when nothing was changed. Figures that weren't changed play no part."""
    if not moves:
        return None
    levers = list(moves)
    starts = history[levers]
    changes = starts.shift(-months) - starts
    returns = _change(market, months).reindex(history.index)
    usable = starts.notna().all(axis=1) & changes.notna().all(axis=1) & returns.notna()
    starts, changes, returns = starts[usable], changes[usable], returns[usable]
    if len(returns) < COUNT * months:
        return None

    typical_level, typical_move = starts.std(), changes.std()
    wanted_start = pd.Series({k: a for k, (a, _) in moves.items()})
    wanted_move = pd.Series({k: b - a for k, (a, b) in moves.items()})
    level_gap = ((starts - wanted_start) / typical_level) ** 2
    move_gap = ((changes - wanted_move) / typical_move) ** 2
    distance = (level_gap + move_gap).sum(axis=1).to_numpy()
    chosen = _apart(distance, months)

    rates = {name: _change(series, months) for name, series in (others or {}).items()}
    episodes = []
    for i in chosen:
        first = returns.index[i]
        last = first + months
        row = history.loc[first, levers], history.loc[last, levers]
        episodes.append(
            Episode(
                first=first,
                last=last,
                moves={k: (float(row[0][k]), float(row[1][k])) for k in levers},
                market=float(returns.iloc[i]),
                others={n: float(r[first]) for n, r in rates.items() if pd.notna(r.get(first))},
                recession=any(
                    first < pd.Period(end, "M") and last > pd.Period(start, "M")
                    for start, end in RECESSIONS
                ),
            )
        )
    found = np.sort([e.market for e in episodes])
    usual = np.sort(returns.to_numpy())
    third = len(usual) // 3
    return Outcome(
        episodes=episodes,
        bear=float(found[:THIRD].mean()),
        middle=float(np.median(found)),
        bull=float(found[-THIRD:].mean()),
        up=int((found > 0).sum()),
        usual_bear=float(usual[:third].mean()),
        usual_middle=float(np.median(usual)),
        usual_bull=float(usual[-third:].mean()),
        usual_up=float((usual > 0).mean()),
        unseen=[
            LEVERS[k].name
            for k in levers
            if not changes[k].min() <= wanted_move[k] <= changes[k].max()
        ],
        loose=float(np.sqrt(distance[chosen] / (2 * len(levers))).mean()) > FAR,
    )


def _change(series: pd.Series, months: int) -> pd.Series:
    return (series.shift(-months) / series - 1) * 100


def _apart(distance: np.ndarray, months: int) -> list[int]:
    """The closest periods that don't overlap, so one event isn't counted many times."""
    chosen: list[int] = []
    for i in np.argsort(distance, kind="stable"):
        if all(abs(i - j) >= months for j in chosen):
            chosen.append(int(i))
            if len(chosen) == COUNT:
                break
    return chosen


def for_ticker(outcome: Outcome, beta: float) -> tuple[float, float, float]:
    """A rough (bear, middle, bull): the market's move times how strongly the stock follows it."""
    return tuple(max(beta * x, -100.0) for x in (outcome.bear, outcome.middle, outcome.bull))


def season(period: pd.Period) -> str:
    day: date = period.start_time.date()
    return f"{day:%b %Y}"
