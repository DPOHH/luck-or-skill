"""Price levels, likely range, market backdrop and fair value for one ticker.

None of this changes the score.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

import pandas as pd

from luck_or_skill.config import Settings
from luck_or_skill.data.market import MarketData
from luck_or_skill.indicators.backdrop import NAMES, YIELD, Driver, drivers
from luck_or_skill.indicators.levels import (
    Levels,
    find_levels,
    likely_range,
    yearly_volatility,
)
from luck_or_skill.indicators.value import FairValue, fair_value
from luck_or_skill.models import Bars, Fundamentals, Missing

RANGE_DAYS = 20  # trading days, about four weeks
NARROW, WIDE = 1.0, 2.0  # held 66% and 92% of the time when tested


@dataclass(frozen=True)
class Outlook:
    price: float
    levels: Levels | None
    narrow: tuple[float, float] | None
    wide: tuple[float, float] | None
    options_range: tuple[float, float] | None  # the same span as `narrow`, from option prices
    drivers: list[Driver]
    markets: list[Bars | Missing]
    fundamentals: Fundamentals | Missing
    value: FairValue | None

    @property
    def reward_to_risk(self) -> float | None:
        """Distance up to the nearest resistance ÷ distance down to the nearest support."""
        if not self.levels or not self.levels.supports or not self.levels.resistances:
            return None
        up = self.levels.resistances[0].low - self.price
        down = self.price - self.levels.supports[0].high
        return up / down if up > 0 and down > 0 else None


def build_outlook(
    symbol: str,
    price: float,
    frame: pd.DataFrame,
    implied_volatility: float | None,
    beta: float | None,
    today: date,
    market: MarketData,
    settings: Settings,
) -> Outlook:
    markets = [market.history(s) for s in NAMES]
    frames = {
        b.symbol: b.df(completed_only=True)
        for b in markets
        if isinstance(b, Bars) and len(b.bars) > 1
    }
    volatility = yearly_volatility(frame)
    ranges = [
        likely_range(price, v, RANGE_DAYS, width) if v else None
        for v, width in ((volatility, NARROW), (volatility, WIDE), (implied_volatility, NARROW))
    ]
    fundamentals = market.fundamentals(symbol)
    value = None
    if isinstance(fundamentals, Fundamentals) and not fundamentals.not_applicable:
        rate = float(frames[YIELD]["close"].iloc[-1]) / 100 if YIELD in frames else None
        value = fair_value(
            fundamentals, frame["close"], price, rate, beta, today, settings.config.valuation
        )
    return Outlook(
        price=price,
        levels=find_levels(frame, price),
        narrow=ranges[0],
        wide=ranges[1],
        options_range=ranges[2],
        drivers=drivers(frame, frames),
        markets=markets,
        fundamentals=fundamentals,
        value=value if value and value.estimates else None,
    )
