"""Support and resistance zones, and how far the price usually travels."""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date

import numpy as np
import pandas as pd

from luck_or_skill.indicators import series as s

LOOKBACK = 252  # a year of daily bars
MIN_BARS = 60
SIDE = 5  # a turning point is the highest or lowest of the 5 bars either side
ZONE_ATR = 1.0  # turning points within one average daily range belong to the same zone
SHOWN = 3
VOL_DAYS = 60


@dataclass(frozen=True)
class Zone:
    low: float
    high: float
    turns: int  # how often the price turned here in the past year
    last_turn: date | None
    marks: tuple[str, ...]  # moving averages and yearly extremes inside the zone


@dataclass(frozen=True)
class Levels:
    supports: list[Zone]  # nearest first
    resistances: list[Zone]
    inside: Zone | None  # the zone the price is in now
    atr: float


def find_levels(frame: pd.DataFrame, price: float) -> Levels | None:
    """Zones where the price turned before. None when there is too little history."""
    if len(frame) < MIN_BARS:
        return None
    atr = float(s.atr(frame).iloc[-1])
    if not atr > 0:
        return None
    year = frame.iloc[-LOOKBACK:]
    days = year.index.date
    window = 2 * SIDE + 1
    highs, lows = year["high"], year["low"]
    peaks = highs == highs.rolling(window, center=True).max()
    dips = lows == lows.rolling(window, center=True).min()
    points: list[tuple[float, date | None, str | None]] = [
        *((float(p), d, None) for p, d in zip(highs[peaks], days[peaks], strict=True)),
        *((float(p), d, None) for p, d in zip(lows[dips], days[dips], strict=True)),
        (float(highs.max()), None, "52-week high"),
        (float(lows.min()), None, "52-week low"),
    ]
    for n in (50, 200):
        if len(frame) >= n:
            points.append((float(frame["close"].iloc[-n:].mean()), None, f"{n}-day average"))
    zones = [_zone(group) for group in _group(points, ZONE_ATR * atr)]
    below = [z for z in zones if z.high < price]
    above = [z for z in zones if z.low > price]
    inside = next((z for z in zones if z.low <= price <= z.high), None)
    return Levels(below[::-1][:SHOWN], above[:SHOWN], inside, atr)


def _group(points: list, width: float) -> list[list]:
    groups: list[list] = []
    for point in sorted(points, key=lambda p: p[0]):
        if groups and point[0] - groups[-1][0][0] <= width:
            groups[-1].append(point)
        else:
            groups.append([point])
    return groups


def _zone(group: list) -> Zone:
    turns = [day for _, day, _ in group if day]
    marks = tuple(mark for *_, mark in group if mark)
    return Zone(group[0][0], group[-1][0], len(turns), max(turns, default=None), marks)


def yearly_volatility(frame: pd.DataFrame, n: int = VOL_DAYS) -> float | None:
    """How much the price has been moving, as a yearly rate."""
    moves = np.log(frame["adj_close"]).diff().iloc[-n:].dropna()
    if len(moves) < n:
        return None
    value = float(moves.std() * math.sqrt(252))
    return value if value > 0 else None


def likely_range(price: float, volatility: float, days: int, width: float) -> tuple[float, float]:
    """Where the price may be after `days` trading days, `width` standard moves either way."""
    move = width * volatility * math.sqrt(days / 252)
    return price * math.exp(-move), price * math.exp(move)
