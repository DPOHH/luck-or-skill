"""How much a ticker moves, and what could jolt it."""

from __future__ import annotations

from datetime import date

import pandas as pd

from luck_or_skill.indicators import series as s

BETA_WEEKS = 104
MIN_BETA_WEEKS = 52


def atr_pct(frame: pd.DataFrame) -> float | None:
    if len(frame) < 15:
        return None
    return float(s.atr(frame).iloc[-1] / frame["close"].iloc[-1] * 100)


def beta(frame: pd.DataFrame, benchmark: pd.DataFrame) -> float | None:
    """From weekly returns, because Singapore and US trading days don't overlap."""
    both = pd.concat([_weekly_returns(frame), _weekly_returns(benchmark)], axis=1, join="inner")
    both = both.dropna().iloc[-BETA_WEEKS:]
    if len(both) < MIN_BETA_WEEKS:
        return None
    variance = both.iloc[:, 1].var()
    return float(both.iloc[:, 0].cov(both.iloc[:, 1]) / variance) if variance > 0 else None


def max_drawdown_pct(frame: pd.DataFrame) -> float | None:
    """The worst fall from a peak close to a later close in the past year, as a positive number."""
    if len(frame) < 2:
        return None
    year = frame["close"][frame.index > frame.index[-1] - pd.DateOffset(years=1)]
    return float((1 - year / year.cummax()).max() * 100)


def days_until(event: date, today: date) -> int:
    return (event - today).days


def _weekly_returns(frame: pd.DataFrame) -> pd.Series:
    closes = frame["adj_close"].copy()
    closes.index = pd.DatetimeIndex(closes.index.date)
    weekly = closes.resample("W-FRI").last()
    if closes.index[-1] < weekly.index[-1]:
        weekly = weekly.iloc[:-1]  # this week isn't over
    return weekly.pct_change()
