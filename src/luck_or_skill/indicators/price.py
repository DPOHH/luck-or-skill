"""Where the price sits against its own history."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

import pandas as pd

from luck_or_skill.data.clean import suspect_ticks
from luck_or_skill.models import Bars


@dataclass(frozen=True)
class Extreme:
    price: float
    day: date

    def away_pct(self, price: float) -> float:
        return (price / self.price - 1) * 100


@dataclass(frozen=True)
class PricePosition:
    all_time_high: Extreme
    all_time_low: Extreme
    year_high: Extreme
    year_low: Extreme
    history_start: date
    ignored_ticks: list[date]


def price_position(bars: Bars) -> PricePosition:
    """Highs and lows from split-adjusted intraday extremes, leaving out suspected bad ticks."""
    frame = bars.df()
    bad_lows, bad_highs = suspect_ticks(frame)
    days = pd.Index(frame.index.date)
    highs = frame["high"][~days.isin(bad_highs)]
    lows = frame["low"][~days.isin(bad_lows)]
    year_ago = frame.index[-1] - pd.DateOffset(years=1)
    return PricePosition(
        all_time_high=_highest(highs),
        all_time_low=_lowest(lows),
        year_high=_highest(highs[highs.index > year_ago]),
        year_low=_lowest(lows[lows.index > year_ago]),
        history_start=frame.index[0].date(),
        ignored_ticks=[*bad_lows, *bad_highs],
    )


def _highest(series: pd.Series) -> Extreme:
    return Extreme(float(series.max()), series.idxmax().date())


def _lowest(series: pd.Series) -> Extreme:
    return Extreme(float(series.min()), series.idxmin().date())
