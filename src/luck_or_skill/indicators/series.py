"""Standard indicators as whole series. Frames need open, high, low, close and volume columns."""

from __future__ import annotations

import numpy as np
import pandas as pd


def sma(x: pd.Series, n: int) -> pd.Series:
    return x.rolling(n).mean()


def wma(x: pd.Series, n: int) -> pd.Series:
    weights = np.arange(1, n + 1) / (n * (n + 1) / 2)
    return x.rolling(n).apply(lambda window: float(window @ weights), raw=True)


def _smooth(x: pd.Series, n: int, alpha: float) -> pd.Series:
    """Exponential smoothing that starts from the simple average of the first n values."""
    first = x.first_valid_index()
    if first is None or len(values := x.loc[first:]) < n:
        return pd.Series(np.nan, index=x.index)
    seeded = values.copy().astype(float)
    seeded.iloc[: n - 1] = np.nan
    seeded.iloc[n - 1] = values.iloc[:n].mean()
    return seeded.ewm(alpha=alpha, adjust=False).mean().reindex(x.index)


def ema(x: pd.Series, n: int) -> pd.Series:
    return _smooth(x, n, 2 / (n + 1))


def wilder(x: pd.Series, n: int) -> pd.Series:
    """Wilder's slower smoothing, used by RSI, ATR and ADX."""
    return _smooth(x, n, 1 / n)


def hull(x: pd.Series, n: int) -> pd.Series:
    return wma(2 * wma(x, n // 2) - wma(x, n), int(n**0.5))


def vwma(close: pd.Series, volume: pd.Series, n: int) -> pd.Series:
    return _ratio(sma(close * volume, n), sma(volume, n))


def rsi(close: pd.Series, n: int = 14) -> pd.Series:
    change = close.diff()
    gain, loss = wilder(change.clip(lower=0), n), wilder(-change.clip(upper=0), n)
    # A price that never moves is neither strong nor weak.
    return (100 * _ratio(gain, gain + loss)).where((gain + loss) != 0, 50.0).where(gain.notna())


def stochastic(
    high: pd.Series, low: pd.Series, close: pd.Series, n: int, smooth_k: int, smooth_d: int
) -> tuple[pd.Series, pd.Series]:
    lowest, highest = low.rolling(n).min(), high.rolling(n).max()
    k = sma(100 * _ratio(close - lowest, highest - lowest), smooth_k)
    return k, sma(k, smooth_d)


def stochastic_rsi(close: pd.Series) -> tuple[pd.Series, pd.Series]:
    strength = rsi(close, 14)
    return stochastic(strength, strength, strength, 14, 3, 3)


def cci(frame: pd.DataFrame, n: int = 20) -> pd.Series:
    price = typical(frame)
    average = sma(price, n)
    deviation = price.rolling(n).apply(lambda w: float(np.abs(w - w.mean()).mean()), raw=True)
    return _ratio(price - average, 0.015 * deviation)


def true_range(frame: pd.DataFrame) -> pd.Series:
    before = frame["close"].shift()
    spans = [
        frame["high"] - frame["low"],
        (frame["high"] - before).abs(),
        (frame["low"] - before).abs(),
    ]
    return pd.concat(spans, axis=1).max(axis=1).where(before.notna())


def atr(frame: pd.DataFrame, n: int = 14) -> pd.Series:
    return wilder(true_range(frame), n)


def adx(frame: pd.DataFrame, n: int = 14) -> tuple[pd.Series, pd.Series, pd.Series]:
    """(ADX, +DI, -DI)."""
    up, down = frame["high"].diff(), -frame["low"].diff()
    plus = up.where((up > down) & (up > 0), 0.0).where(up.notna())
    minus = down.where((down > up) & (down > 0), 0.0).where(down.notna())
    span = atr(frame, n)
    plus_di, minus_di = (100 * _ratio(wilder(x, n), span) for x in (plus, minus))
    strength = 100 * _ratio((plus_di - minus_di).abs(), plus_di + minus_di)
    return wilder(strength, n), plus_di, minus_di


def macd(close: pd.Series) -> tuple[pd.Series, pd.Series]:
    """(MACD, signal line)."""
    line = ema(close, 12) - ema(close, 26)
    return line, ema(line, 9)


def awesome(frame: pd.DataFrame) -> pd.Series:
    middle = (frame["high"] + frame["low"]) / 2
    return sma(middle, 5) - sma(middle, 34)


def williams_r(frame: pd.DataFrame, n: int = 14) -> pd.Series:
    highest, lowest = frame["high"].rolling(n).max(), frame["low"].rolling(n).min()
    return -100 * _ratio(highest - frame["close"], highest - lowest)


def bull_bear_power(frame: pd.DataFrame, n: int = 13) -> tuple[pd.Series, pd.Series]:
    average = ema(frame["close"], n)
    return frame["high"] - average, frame["low"] - average


def ultimate(frame: pd.DataFrame) -> pd.Series:
    before = frame["close"].shift()
    floor = pd.concat([frame["low"], before], axis=1).min(axis=1)
    pressure, span = (frame["close"] - floor).where(before.notna()), true_range(frame)
    short, medium, long = (
        _ratio(pressure.rolling(n).sum(), span.rolling(n).sum()) for n in (7, 14, 28)
    )
    return 100 * (4 * short + 2 * medium + long) / 7


def ichimoku(frame: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.Series, pd.Series]:
    """(conversion, base, span A, span B), with the cloud as drawn under each day's price.

    The cloud is drawn 25 bars ahead of the day it was calculated. Undrawn, span A is the average
    of conversion and base, so "conversion > base > span A" could never be true.
    """

    def middle(n: int) -> pd.Series:
        return (frame["high"].rolling(n).max() + frame["low"].rolling(n).min()) / 2

    conversion, base = middle(9), middle(26)
    return conversion, base, ((conversion + base) / 2).shift(25), middle(52).shift(25)


def typical(frame: pd.DataFrame) -> pd.Series:
    return (frame["high"] + frame["low"] + frame["close"]) / 3


def obv(frame: pd.DataFrame) -> pd.Series:
    return (np.sign(frame["close"].diff()).fillna(0) * frame["volume"]).cumsum()


def money_flow(frame: pd.DataFrame) -> pd.Series:
    """Volume signed by where the close fell in the day's range: +volume at the high, - at the low."""
    span = frame["high"] - frame["low"]
    position = _ratio(2 * frame["close"] - frame["high"] - frame["low"], span)
    return position.fillna(0) * frame["volume"]


def cmf(frame: pd.DataFrame, n: int = 20) -> pd.Series:
    return _ratio(money_flow(frame).rolling(n).sum(), frame["volume"].rolling(n).sum())


def accumulation(frame: pd.DataFrame) -> pd.Series:
    return money_flow(frame).cumsum()


def mfi(frame: pd.DataFrame, n: int = 14) -> pd.Series:
    price = typical(frame)
    flow, change = price * frame["volume"], price.diff()
    up = flow.where(change > 0, 0.0).where(change.notna()).rolling(n).sum()
    down = flow.where(change < 0, 0.0).where(change.notna()).rolling(n).sum()
    return 100 * _ratio(up, up + down)


def _ratio(top: pd.Series, bottom: pd.Series) -> pd.Series:
    """Division that gives a blank, not infinity, when the bottom is zero."""
    return top / bottom.where(bottom != 0)
