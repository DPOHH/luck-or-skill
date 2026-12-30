"""What the price did after each score. The rules are in section 8 of SCORING.md."""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
import pandas as pd

from luck_or_skill.config import Buckets, Weights
from luck_or_skill.scoring.overall import LABELS, LEAN_DOWN, LEAN_UP, label

HORIZONS = (5, 20, 60)  # trading days
MIN_SAMPLES = 30
ALL = "All scores"
NOT_ENOUGH, FEW, ENOUGH = "Not enough data", "Few separate periods", "Enough data"


@dataclass(frozen=True)
class Result:
    """One bucket at one horizon. Returns are in percent."""

    horizon: int
    bucket: str
    days: int
    periods: int  # days far enough apart that their returns don't overlap
    average: float | None  # None until there are enough samples
    against_spy: float | None
    margin: float | None  # rough 95% margin on the figure that is compared
    beat_spy: float | None  # share of days, in percent

    @property
    def evidence(self) -> str:
        if self.days < MIN_SAMPLES:
            return NOT_ENOUGH
        return FEW if self.periods < MIN_SAMPLES else ENOUGH


@dataclass(frozen=True)
class Verdict:
    """Did high scores do better than low ones? Returns are against SPY, in percent."""

    horizon: int
    days: int
    high: float  # average after a score of 6 or more
    low: float  # average after a score of 4 or less
    likely: tuple[float, float]  # rough 95% range for the true gap
    years: dict[int, float]  # the gap in each year with enough of both

    @property
    def gap(self) -> float:
        return self.high - self.low

    @property
    def proven(self) -> bool:
        return self.likely[0] > 0

    @property
    def years_won(self) -> int:
        return sum(gap > 0 for gap in self.years.values())


def later_returns(frame: pd.DataFrame, benchmark: pd.DataFrame | None) -> pd.DataFrame:
    """For each session: the return from the next open to the close 5, 20 and 60 days later.

    Dividends are included. `vs_N` is the same return minus SPY's over the same dates. Both are
    blank until the days have passed.
    """
    days = np.array(frame.index.date)
    entry, close = _open(frame).shift(-1), frame["adj_close"]
    result = pd.DataFrame({"position": range(len(frame))}, index=days)
    for n in HORIZONS:
        own = close.shift(-n) / entry - 1
        result[f"return_{n}"] = own.to_numpy() * 100
        if benchmark is not None:
            result[f"vs_{n}"] = (own.to_numpy() - _over_same_days(benchmark, days, n)) * 100
    return result


def _open(frame: pd.DataFrame) -> pd.Series:
    """The open, adjusted for dividends in the same way as the close."""
    price = frame["open"] * frame["adj_close"] / frame["close"]
    return price.where(price > 0)


def _over_same_days(benchmark: pd.DataFrame, days: np.ndarray, n: int) -> np.ndarray:
    """SPY's return between the same two dates. Exchanges have different holidays."""
    theirs = np.array(benchmark.index.date)
    opens, closes = _open(benchmark).to_numpy(), benchmark["adj_close"].to_numpy()
    result = np.full(len(days), np.nan)
    for i in range(len(days) - n):
        first = np.searchsorted(theirs, days[i + 1], side="left")
        last = np.searchsorted(theirs, days[i + n], side="right") - 1
        if first <= last and theirs[-1] >= days[i + n]:
            result[i] = closes[last] / opens[first] - 1
    return result


def with_returns(scores: pd.DataFrame, returns: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """Join saved scores to what happened next. Scores without matching price bars are dropped."""
    parts = [
        rows.merge(returns[symbol], left_on="session", right_index=True)
        for symbol, rows in scores.groupby("symbol")
        if symbol in returns
    ]
    return pd.concat(parts, ignore_index=True) if parts else pd.DataFrame()


def partial_score(scores: pd.DataFrame, weights: Weights) -> pd.Series:
    """Technical and Volume only, at their usual weights.

    Options and News aren't filled in with 5: that would pull every score towards the middle and
    leave the strong and weak buckets empty.
    """
    a, b = weights.technical, weights.volume_pressure
    if a + b == 0:
        a = b = 1
    return (scores["technical"] * a + scores["volume_pressure"] * b) / (a + b)


def summarise(
    samples: pd.DataFrame, score: pd.Series, buckets: Buckets, horizon: int, compare: str = "vs"
) -> list[Result]:
    """One row per bucket, then one for every score. `compare` is "vs" or "return"."""
    figure = samples[f"{compare}_{horizon}"]
    ready = figure.notna() & score.notna()
    names = score[ready].round(1).map(lambda s: label(s, buckets))
    rows = [(name, samples[ready][names == name]) for name in LABELS]
    return [_result(name, part, horizon, compare) for name, part in [*rows, (ALL, samples[ready])]]


def _result(name: str, part: pd.DataFrame, horizon: int, compare: str) -> Result:
    days, periods = len(part), separate_periods(part, horizon)
    if days < MIN_SAMPLES:
        return Result(horizon, name, days, periods, None, None, None, None)
    figure = part[f"{compare}_{horizon}"]
    against = part[f"vs_{horizon}"] if compare == "vs" else None
    return Result(
        horizon,
        name,
        days,
        periods,
        average=float(part[f"return_{horizon}"].mean()),
        against_spy=None if against is None else float(against.mean()),
        # Overlapping days repeat each other, so only separate periods count as evidence.
        margin=float(1.96 * figure.std() / math.sqrt(periods)) if periods > 1 else None,
        beat_spy=None if against is None else float((against > 0).mean() * 100),
    )


def separate_periods(part: pd.DataFrame, horizon: int) -> int:
    total = 0
    for _, rows in part.groupby("symbol"):
        free_from = -1
        for position in sorted(rows["position"]):
            if position >= free_from:
                total += 1
                free_from = position + horizon
    return total


def verdict(samples: pd.DataFrame, score: pd.Series, horizon: int) -> Verdict | None:
    """High scores against low ones, with the range the true gap probably lies in.

    The range redraws whole quarters at random 5,000 times. Days close together, and stocks on the
    same day, move together, so treating each day as separate evidence would look far too sure.
    """
    if samples.empty:
        return None
    data = pd.DataFrame(
        {
            "after": samples[f"vs_{horizon}"].to_numpy(),
            "score": score.round(1).to_numpy(),
            "day": pd.to_datetime(samples["session"]).to_numpy(),
        }
    ).dropna()
    high, low = data[data["score"] >= LEAN_UP], data[data["score"] <= LEAN_DOWN]
    if min(len(high), len(low)) < MIN_SAMPLES:
        return None

    quarters = data["day"].dt.to_period("Q")
    order = sorted(quarters.unique())
    sums = [
        part.groupby(quarters)["after"].agg(["sum", "count"]).reindex(order, fill_value=0)
        for part in (high, low)
    ]
    picks = np.random.default_rng(0).integers(0, len(order), (5000, len(order)))
    drawn = [table.to_numpy(float)[picks].sum(axis=1) for table in sums]
    with np.errstate(invalid="ignore", divide="ignore"):
        gaps = drawn[0][:, 0] / drawn[0][:, 1] - drawn[1][:, 0] / drawn[1][:, 1]
    least, most = np.nanpercentile(gaps, [2.5, 97.5])

    years = {}
    for year in sorted(data["day"].dt.year.unique()):
        a, b = (part.loc[part["day"].dt.year == year, "after"] for part in (high, low))
        if min(len(a), len(b)) >= MIN_SAMPLES:
            years[int(year)] = float(a.mean() - b.mean())
    return Verdict(
        horizon=horizon,
        days=len(data),
        high=float(high["after"].mean()),
        low=float(low["after"].mean()),
        likely=(float(least), float(most)),
        years=years,
    )
