"""Volume and buying or selling pressure. Uses completed daily bars."""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
import pandas as pd

from luck_or_skill.indicators import series as s

SPIKE = 2.0
ACCUMULATION, NEUTRAL, DISTRIBUTION = "accumulation", "neutral", "distribution"


@dataclass(frozen=True)
class VolumeMetrics:
    """None means there wasn't enough data. It never stands for zero."""

    volume: float
    rvol_20: float | None
    rvol_50: float | None
    day_change_pct: float | None
    obv_above_average: bool | None  # OBV against its own 20-day average
    obv_average_rising: bool | None  # that average against five days earlier
    up_down_ratio: float | None  # infinite when no volume fell on down days
    cmf: float | None
    ad_slope: float | None
    mfi: float | None

    @property
    def spike(self) -> bool:
        return self.rvol_20 is not None and self.rvol_20 > SPIKE


def volume_metrics(frame: pd.DataFrame) -> VolumeMetrics:
    close, volume = frame["close"], frame["volume"]
    obv = s.obv(frame)
    obv_average = s.sma(obv, 20)
    enough_obv = len(frame) >= 26
    return VolumeMetrics(
        volume=float(volume.iloc[-1]),
        rvol_20=_relative(volume, 20),
        rvol_50=_relative(volume, 50),
        day_change_pct=_value(close.pct_change().iloc[-1] * 100) if len(frame) > 1 else None,
        obv_above_average=bool(obv.iloc[-1] > obv_average.iloc[-1]) if enough_obv else None,
        obv_average_rising=(
            bool(obv_average.iloc[-1] > obv_average.iloc[-6]) if enough_obv else None
        ),
        up_down_ratio=_up_down(close, volume, 50),
        cmf=_value(s.cmf(frame).iloc[-1]),
        ad_slope=_ad_slope(frame, 50),
        mfi=_value(s.mfi(frame).iloc[-1]),
    )


def vwap(frame: pd.DataFrame) -> float | None:
    """Average price paid across the latest session's intraday bars."""
    day = frame[frame.index.date == frame.index[-1].date()]
    total = day["volume"].sum()
    return float((s.typical(day) * day["volume"]).sum() / total) if total > 0 else None


def pressure_label(value: float | None, low: float, high: float, inclusive: bool) -> str | None:
    if value is None:
        return None
    if value > high or (inclusive and value == high):
        return ACCUMULATION
    if value < low or (inclusive and value == low):
        return DISTRIBUTION
    return NEUTRAL


def _relative(volume: pd.Series, n: int) -> float | None:
    """The last day against the n days before it, so a spike can't raise its own yardstick."""
    if len(volume) <= n:
        return None
    average = volume.iloc[-n - 1 : -1].mean()
    return float(volume.iloc[-1] / average) if average > 0 else None


def _up_down(close: pd.Series, volume: pd.Series, n: int) -> float | None:
    if len(close) <= n:
        return None
    change = close.diff().iloc[-n:]
    recent = volume.iloc[-n:]
    up, down = recent[change > 0].sum(), recent[change < 0].sum()
    if down > 0:
        return float(up / down)
    return math.inf if up > 0 else None


def _ad_slope(frame: pd.DataFrame, n: int) -> float | None:
    """Daily rise of the A/D line over n days, as a share of average volume."""
    if len(frame) < n:
        return None
    average = frame["volume"].iloc[-n:].mean()
    if not average > 0:
        return None
    line = s.accumulation(frame).iloc[-n:].to_numpy()
    return float(np.polyfit(np.arange(n), line, 1)[0] / average)


def _value(x: float) -> float | None:
    return float(x) if np.isfinite(x) else None
