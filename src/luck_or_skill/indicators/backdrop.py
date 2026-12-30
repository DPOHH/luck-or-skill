"""How the wider market has been moving, and how closely this ticker follows it."""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
import pandas as pd

VIX, YIELD, DOLLAR, TIPS, TREASURIES = "^VIX", "^TNX", "DX-Y.NYB", "TIP", "IEF"
NAMES = {
    VIX: "VIX",
    YIELD: "US 10-year yield",
    DOLLAR: "Dollar index",
    TIPS: "Inflation-linked Treasuries (TIP)",
    TREASURIES: "Ordinary Treasuries (IEF)",
}
WEEKS, MIN_WEEKS = 104, 52
RECENT_WEEKS = 4
CLEAR_LINK = 0.2  # about the smallest link that chance rarely produces in 104 weeks
TYPICAL_SHARE = 0.5  # a smaller move than half the usual one counts as no move
LARGE = 0.9  # a move larger than 9 in 10


@dataclass(frozen=True)
class Driver:
    name: str
    level: str
    change: float  # over four weeks: percent, or percentage points for the yield
    in_points: bool
    link: float | None  # correlation of weekly moves, -1 to +1
    push: int  # -1 pulls this ticker down, +1 lifts it, 0 no clear effect
    if_against: float | None  # usual move in the ticker, %, after a large adverse move
    if_helpful: float | None


def drivers(frame: pd.DataFrame, markets: dict[str, pd.DataFrame]) -> list[Driver]:
    """Only the markets with data. Weekly moves, because trading hours differ by country."""
    own = _moves(np.log(weekly(frame["adj_close"])))
    found = []
    for name, series, show, in_points in _series(markets):
        moves = _moves(weekly(series))
        both = pd.concat([own, moves], axis=1, join="inner").dropna().iloc[-WEEKS:]
        recent = moves.iloc[-WEEKS:].rolling(RECENT_WEEKS).sum().dropna()
        if len(recent) < MIN_WEEKS - RECENT_WEEKS:
            continue
        earlier = series[series.index <= series.index[-1] - pd.Timedelta(weeks=RECENT_WEEKS)]
        change = float(series.iloc[-1] - earlier.iloc[-1])
        link = slope = None
        if len(both) >= MIN_WEEKS and both.iloc[:, 0].std() > 0 and both.iloc[:, 1].std() > 0:
            link = float(both.iloc[:, 0].corr(both.iloc[:, 1]))
            slope = link * float(both.iloc[:, 0].std() / both.iloc[:, 1].std())
        clear = link is not None and abs(link) >= CLEAR_LINK
        moved = abs(change) >= TYPICAL_SHARE * float(recent.std())
        effects = [slope * float(recent.quantile(q)) for q in (1 - LARGE, LARGE)] if clear else None
        found.append(
            Driver(
                name=name,
                level=show,
                change=change if in_points else (math.exp(change) - 1) * 100,
                in_points=in_points,
                link=link,
                push=int(np.sign(link * change)) if clear and moved else 0,
                if_against=(math.exp(min(effects)) - 1) * 100 if effects else None,
                if_helpful=(math.exp(max(effects)) - 1) * 100 if effects else None,
            )
        )
    return found


def weekly(series: pd.Series) -> pd.Series:
    """Friday values. An unfinished week is left out."""
    daily = pd.Series(series.to_numpy(), index=pd.DatetimeIndex(series.index.date))
    result = daily.resample("W-FRI").last()
    return result.iloc[:-1] if daily.index[-1] < result.index[-1] else result


def _moves(series: pd.Series) -> pd.Series:
    return series.diff().dropna()


def _series(markets: dict[str, pd.DataFrame]) -> list[tuple[str, pd.Series, str, bool]]:
    """(name, daily series, latest level, whether moves are in points)."""

    def get(symbol: str, column: str = "close") -> pd.Series:
        values = markets[symbol][column]
        return pd.Series(values.to_numpy(), index=pd.DatetimeIndex(values.index.date))

    rows = []
    if VIX in markets:
        rows.append((NAMES[VIX], np.log(x := get(VIX)), f"{x.iloc[-1]:.1f}", False))
    if TIPS in markets and TREASURIES in markets:
        # Inflation-linked bonds beat ordinary ones when investors expect more inflation.
        ratio = np.log(get(TIPS, "adj_close")) - np.log(get(TREASURIES, "adj_close"))
        rows.append(("Expected inflation (TIP ÷ IEF)", ratio.dropna(), "–", False))
    if YIELD in markets:
        rows.append((NAMES[YIELD], x := get(YIELD), f"{x.iloc[-1]:.2f}%", True))
    if DOLLAR in markets:
        rows.append((NAMES[DOLLAR], np.log(x := get(DOLLAR)), f"{x.iloc[-1]:.1f}", False))
    return rows
