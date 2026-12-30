"""TradingView-style technical rating: 15 moving-average votes and 11 oscillator votes."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from luck_or_skill.indicators import series as s

MIN_BARS = 200
LENGTHS = (10, 20, 30, 50, 100, 200)
AverageGroups = {
    "short-term": ("SMA 10", "EMA 10", "SMA 20", "EMA 20", "Hull MA 9", "VWMA 20"),
    "medium-term": ("SMA 30", "EMA 30", "SMA 50", "EMA 50", "Ichimoku"),
    "long-term": ("SMA 100", "EMA 100", "SMA 200", "EMA 200"),
}


@dataclass(frozen=True)
class Vote:
    name: str
    value: int  # -1, 0 or +1
    reading: float  # the indicator's latest value


@dataclass(frozen=True)
class Trend:
    close: float
    averages: dict[str, float]
    average_votes: list[Vote]
    oscillator_votes: list[Vote]
    rsi: float
    macd: float
    macd_signal: float
    adx: float
    atr_pct: float

    @property
    def average_rating(self) -> float:
        return sum(v.value for v in self.average_votes) / len(self.average_votes)

    @property
    def oscillator_rating(self) -> float:
        return sum(v.value for v in self.oscillator_votes) / len(self.oscillator_votes)

    @property
    def rating(self) -> float:
        return (self.average_rating + self.oscillator_rating) / 2

    @property
    def label(self) -> str:
        return rating_label(self.rating)

    @property
    def stack(self) -> str:
        short, medium, long = (self.averages[f"SMA {n}"] for n in (20, 50, 200))
        if short > medium > long:
            return "20 > 50 > 200, the order of an uptrend"
        if short < medium < long:
            return "20 < 50 < 200, the order of a downtrend"
        return "mixed"

    def distance_pct(self, average: str) -> float:
        return (self.close / self.averages[average] - 1) * 100


def rating_label(rating: float) -> str:
    if rating > 0.5:
        return "Strong Buy"
    if rating > 0.1:
        return "Buy"
    if rating >= -0.1:
        return "Neutral"
    return "Sell" if rating >= -0.5 else "Strong Sell"


def trend(frame: pd.DataFrame) -> Trend | None:
    """None when there are too few bars for the 200-day average."""
    if len(frame) < MIN_BARS:
        return None
    close, volume = frame["close"], frame["volume"]
    price = float(close.iloc[-1])

    averages = {}
    for n in LENGTHS:
        averages[f"SMA {n}"] = s.sma(close, n)
        averages[f"EMA {n}"] = s.ema(close, n)
    averages["Hull MA 9"] = s.hull(close, 9)
    averages["VWMA 20"] = s.vwma(close, volume, 20)
    latest = {name: float(x.iloc[-1]) for name, x in averages.items()}

    average_votes = [Vote(n, _sign(price - v), v) for n, v in latest.items() if np.isfinite(v)]
    average_votes += [Vote(n, 0, v) for n, v in latest.items() if not np.isfinite(v)]
    conversion, base, span_a, span_b = (float(x.iloc[-1]) for x in s.ichimoku(frame))
    average_votes.append(
        Vote(
            "Ichimoku",
            _vote(
                span_a > span_b and base > span_a and conversion > base and price > conversion,
                span_a < span_b and base < span_a and conversion < base and price < conversion,
            ),
            base,
        )
    )

    macd_line, macd_signal = s.macd(close)
    adx, _, _ = s.adx(frame)
    return Trend(
        close=price,
        averages=latest,
        average_votes=average_votes,
        oscillator_votes=_oscillators(frame),
        rsi=float(s.rsi(close).iloc[-1]),
        macd=float(macd_line.iloc[-1]),
        macd_signal=float(macd_signal.iloc[-1]),
        adx=float(adx.iloc[-1]),
        atr_pct=float(s.atr(frame).iloc[-1]) / price * 100,
    )


def _oscillators(frame: pd.DataFrame) -> list[Vote]:
    """A blank reading, such as from a price that never moves, makes every test false: neutral."""
    close = frame["close"]
    in_uptrend, in_downtrend = (
        close.iloc[-1] > (average := s.ema(close, 50).iloc[-1]),
        close.iloc[-1] < average,
    )
    votes = []

    def add(name: str, reading: float, up: bool, down: bool) -> None:
        votes.append(Vote(name, _vote(up, down), float(reading)))

    now, before = _last(s.rsi(close), 2)
    add("RSI 14", now, now < 30 and now > before, now > 70 and now < before)

    (k,), (d,) = (_last(x, 1) for x in s.stochastic(frame["high"], frame["low"], close, 14, 3, 3))
    add("Stochastic", k, k < 20 and d < 20 and k > d, k > 80 and d > 80 and k < d)

    now, before = _last(s.cci(frame), 2)
    add("CCI 20", now, now < -100 and now > before, now > 100 and now < before)

    strength, plus, minus = s.adx(frame)
    (now, before), (up,), (down,) = _last(strength, 2), _last(plus, 1), _last(minus, 1)
    add("ADX 14", now, up > down and now > 20 and now > before, up < down and 20 < now < before)

    a, b, c = _last(s.awesome(frame), 3)
    add(
        "Awesome Oscillator",
        a,
        a > 0 and (b <= 0 or (a > b and b < c)),
        a < 0 and (b >= 0 or (a < b and b > c)),
    )

    now, before = _last(close.diff(10), 2)
    add("Momentum 10", now, now > before, now < before)

    (line,), (signal,) = (_last(x, 1) for x in s.macd(close))
    add("MACD", line - signal, line > signal, line < signal)

    (k,), (d,) = (_last(x, 1) for x in s.stochastic_rsi(close))
    add(
        "Stochastic RSI",
        k,
        in_downtrend and k < 20 and d < 20 and k > d,
        in_uptrend and k > 80 and d > 80 and k < d,
    )

    now, before = _last(s.williams_r(frame), 2)
    add("Williams %R", now, now < -80 and now > before, now > -20 and now < before)

    bull, bear = s.bull_bear_power(frame)
    (bull, bull_before), (bear, bear_before) = _last(bull, 2), _last(bear, 2)
    add(
        "Bull Bear Power",
        bull + bear,
        in_uptrend and bear < 0 and bear > bear_before,
        in_downtrend and bull > 0 and bull < bull_before,
    )

    (now,) = _last(s.ultimate(frame), 1)
    add("Ultimate Oscillator", now, now > 70, now < 30)
    return votes


def _last(x: pd.Series, n: int) -> list[float]:
    """The newest n values, newest first."""
    return [float(v) for v in x.iloc[: -n - 1 : -1]]


def _sign(x: float) -> int:
    return int(np.sign(x))


def _vote(up: bool, down: bool) -> int:
    return 1 if up else -1 if down else 0
