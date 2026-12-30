"""Every indicator against a reference: TA-Lib where it has one, else a plain-loop version."""

import math

import numpy as np
import pandas as pd
import pytest
import talib

from luck_or_skill.indicators import risk
from luck_or_skill.indicators import series as s
from luck_or_skill.indicators.trend import rating_label, trend
from luck_or_skill.indicators.volume import pressure_label, volume_metrics, vwap


def random_bars(n=700, seed=7):
    rng = np.random.default_rng(seed)
    close = 100 * np.exp(np.cumsum(rng.normal(0.0003, 0.02, n)))
    opening = close * np.exp(rng.normal(0, 0.01, n))
    high = np.maximum(opening, close) * (1 + rng.uniform(0, 0.02, n))
    low = np.minimum(opening, close) * (1 - rng.uniform(0, 0.02, n))
    volume = rng.integers(1_000_000, 9_000_000, n).astype(float)
    return frame_of(close, opening, high, low, volume)


def frame_of(close, opening=None, high=None, low=None, volume=None):
    close = np.asarray(close, dtype=float)
    index = pd.bdate_range(end="2026-12-17", periods=len(close), tz="America/New_York")
    return pd.DataFrame(
        {
            "open": close if opening is None else opening,
            "high": close if high is None else high,
            "low": close if low is None else low,
            "close": close,
            "adj_close": close,
            "volume": np.full(len(close), 1000.0) if volume is None else volume,
        },
        index=index,
    )


BARS = random_bars()
O, H, L, C, V = (BARS[c].to_numpy() for c in ("open", "high", "low", "close", "volume"))


def same(ours, reference, last=150):
    """The last 150 of 700 bars, after any difference in starting values has faded."""
    ours, reference = np.asarray(ours)[-last:], np.asarray(reference)[-last:]
    assert np.isfinite(reference).all()
    np.testing.assert_allclose(ours, reference, rtol=1e-6, atol=1e-6)


# Against TA-Lib ---------------------------------------------------------------


@pytest.mark.parametrize("n", [10, 20, 30, 50, 100, 200])
def test_sma_and_ema(n):
    same(s.sma(BARS["close"], n), talib.SMA(C, n))
    same(s.ema(BARS["close"], n), talib.EMA(C, n))


def test_wma():
    same(s.wma(BARS["close"], 9), talib.WMA(C, 9))


def test_rsi():
    same(s.rsi(BARS["close"]), talib.RSI(C, 14))


def test_stochastic():
    k, d = s.stochastic(BARS["high"], BARS["low"], BARS["close"], 14, 3, 3)
    reference_k, reference_d = talib.STOCH(H, L, C, 14, 3, 0, 3, 0)
    same(k, reference_k)
    same(d, reference_d)


def test_cci():
    same(s.cci(BARS), talib.CCI(H, L, C, 20))


def test_atr():
    same(s.atr(BARS), talib.ATR(H, L, C, 14))


def test_adx_and_directional_lines():
    strength, plus, minus = s.adx(BARS)
    same(plus, talib.PLUS_DI(H, L, C, 14))
    same(minus, talib.MINUS_DI(H, L, C, 14))
    same(strength, talib.ADX(H, L, C, 14))


def test_macd():
    line, signal = s.macd(BARS["close"])
    reference_line, reference_signal, _ = talib.MACD(C, 12, 26, 9)
    same(line, reference_line)
    same(signal, reference_signal)


def test_williams_r():
    same(s.williams_r(BARS), talib.WILLR(H, L, C, 14))


def test_ultimate_oscillator():
    same(s.ultimate(BARS), talib.ULTOSC(H, L, C, 7, 14, 28))


def test_obv():
    same(s.obv(BARS).diff(), np.diff(talib.OBV(C, V), prepend=np.nan))


def test_accumulation_distribution():
    same(s.accumulation(BARS), talib.AD(H, L, C, V))


def test_mfi():
    same(s.mfi(BARS), talib.MFI(H, L, C, V, 14))


# Against plain loops, where TA-Lib has no equivalent ----------------------------


def loop(function, start=250):
    return [np.nan] * start + [function(i) for i in range(start, len(C))]


def test_hull():
    def weighted(values):
        return sum((i + 1) * v for i, v in enumerate(values)) / sum(range(1, len(values) + 1))

    def raw(i):
        return 2 * weighted(C[i - 3 : i + 1]) - weighted(C[i - 8 : i + 1])

    same(s.hull(BARS["close"], 9), loop(lambda i: weighted([raw(i - 2), raw(i - 1), raw(i)])))


def test_vwma():
    def one(i):
        days = range(i - 19, i + 1)
        return sum(C[j] * V[j] for j in days) / sum(V[j] for j in days)

    same(s.vwma(BARS["close"], BARS["volume"], 20), loop(one))


def test_awesome_oscillator():
    middle = (H + L) / 2
    same(
        s.awesome(BARS),
        loop(lambda i: middle[i - 4 : i + 1].mean() - middle[i - 33 : i + 1].mean()),
    )


def test_bull_bear_power():
    bull, bear = s.bull_bear_power(BARS)
    average = talib.EMA(C, 13)
    same(bull, H - average)
    same(bear, L - average)


def test_stochastic_rsi():
    strength = talib.RSI(C, 14)

    def raw(i):
        window = strength[i - 13 : i + 1]
        return 100 * (strength[i] - window.min()) / (window.max() - window.min())

    def k(i):
        return np.mean([raw(j) for j in range(i - 2, i + 1)])

    ours_k, ours_d = s.stochastic_rsi(BARS["close"])
    same(ours_k, loop(k))
    same(ours_d, loop(lambda i: np.mean([k(j) for j in range(i - 2, i + 1)])))


def test_ichimoku_uses_the_cloud_drawn_under_todays_price():
    def middle(i, n):
        return (H[i - n + 1 : i + 1].max() + L[i - n + 1 : i + 1].min()) / 2

    conversion, base, span_a, span_b = s.ichimoku(BARS)
    same(conversion, loop(lambda i: middle(i, 9)))
    same(base, loop(lambda i: middle(i, 26)))
    same(span_a, loop(lambda i: (middle(i - 25, 9) + middle(i - 25, 26)) / 2))
    same(span_b, loop(lambda i: middle(i - 25, 52)))


def test_cmf():
    def one(i):
        days = range(i - 19, i + 1)
        flow = sum(((C[j] - L[j]) - (H[j] - C[j])) / (H[j] - L[j]) * V[j] for j in days)
        return flow / sum(V[j] for j in days)

    same(s.cmf(BARS), loop(one))


# Votes and ratings --------------------------------------------------------------


def votes(result):
    return {v.name: v.value for v in [*result.average_votes, *result.oscillator_votes]}


def test_rating_has_all_26_votes():
    result = trend(BARS)
    assert len(result.average_votes) == 15
    assert len(result.oscillator_votes) == 11
    assert result.rating == pytest.approx((result.average_rating + result.oscillator_rating) / 2)


@pytest.mark.parametrize(("drift", "side"), [(1.01, 1), (0.99, -1)])
def test_steady_trend_gets_the_averages_and_ichimoku(drift, side):
    close = 100 * drift ** np.arange(300)
    result = trend(frame_of(close, high=close * 1.002, low=close * 0.998))
    # Hull MA has almost no lag and can overshoot a curved price, so it may differ.
    others = {v.name: v.value for v in result.average_votes if v.name != "Hull MA 9"}
    assert len(others) == 14
    assert set(others.values()) == {side}
    assert ("uptrend" if side > 0 else "downtrend") in result.stack


def test_price_that_never_moves_is_neutral():
    result = trend(frame_of([50.0] * 250))
    assert result.rating == 0
    assert result.rsi == 50


def test_too_little_history_gives_no_rating():
    assert trend(BARS.iloc[:199]) is None
    assert trend(BARS.iloc[:200]) is not None


def vote(up, down):
    return int(up) - int(down)


def test_oscillator_votes_follow_the_published_rules():
    """Recompute the simpler votes from TA-Lib values over many different days."""
    for end in range(400, 700, 7):
        got = votes(trend(BARS.iloc[:end]))
        c, h, lo = C[:end], H[:end], L[:end]
        rsi = talib.RSI(c, 14)
        cci = talib.CCI(h, lo, c, 20)
        will = talib.WILLR(h, lo, c, 14)
        adx, plus, minus = (f(h, lo, c, 14) for f in (talib.ADX, talib.PLUS_DI, talib.MINUS_DI))
        ult = talib.ULTOSC(h, lo, c, 7, 14, 28)[-1]
        expected = {
            "RSI 14": vote(rsi[-1] < 30 and rsi[-1] > rsi[-2], rsi[-1] > 70 and rsi[-1] < rsi[-2]),
            "CCI 20": vote(
                cci[-1] < -100 and cci[-1] > cci[-2], cci[-1] > 100 and cci[-1] < cci[-2]
            ),
            "Williams %R": vote(
                will[-1] < -80 and will[-1] > will[-2], will[-1] > -20 and will[-1] < will[-2]
            ),
            "ADX 14": vote(
                plus[-1] > minus[-1] and adx[-1] > 20 and adx[-1] > adx[-2],
                plus[-1] < minus[-1] and adx[-1] > 20 and adx[-1] < adx[-2],
            ),
            "Ultimate Oscillator": vote(ult > 70, ult < 30),
            "Momentum 10": np.sign((c[-1] - c[-11]) - (c[-2] - c[-12])),
        }
        assert {name: got[name] for name in expected} == expected


@pytest.mark.parametrize(
    ("rating", "label"),
    [
        (0.51, "Strong Buy"),
        (0.5, "Buy"),
        (0.11, "Buy"),
        (0.1, "Neutral"),
        (-0.1, "Neutral"),
        (-0.11, "Sell"),
        (-0.5, "Sell"),
        (-0.51, "Strong Sell"),
    ],
)
def test_rating_labels_at_tradingviews_boundaries(rating, label):
    assert rating_label(rating) == label


# Volume -------------------------------------------------------------------------


def test_relative_volume_excludes_the_day_itself():
    volume = np.array([100.0] * 60 + [300.0])
    m = volume_metrics(frame_of([10.0] * 61, volume=volume))
    assert m.rvol_20 == 3
    assert m.rvol_50 == 3
    assert m.spike


def test_up_down_volume_by_hand():
    # 50 changes: 30 up days on 200 shares, 20 down days on 100 shares. 6000 / 2000 = 3.
    steps = [1] * 30 + [-1] * 20
    close = 100 + np.cumsum([0, *steps])
    volume = np.array([999.0] + [200.0] * 30 + [100.0] * 20)
    assert volume_metrics(frame_of(close, volume=volume)).up_down_ratio == 3


def test_only_up_days_is_infinite_and_no_trades_is_missing():
    rising = frame_of(np.arange(1.0, 61))
    assert volume_metrics(rising).up_down_ratio == math.inf
    silent = volume_metrics(frame_of(np.arange(1.0, 61), volume=np.zeros(60)))
    assert (silent.rvol_20, silent.up_down_ratio, silent.cmf, silent.mfi) == (None,) * 4


def test_accumulation_slope_by_hand():
    # Every close is at the high, so the line climbs by exactly one day's volume each day.
    close = np.full(60, 10.0)
    assert volume_metrics(frame_of(close, high=close, low=close - 1)).ad_slope == pytest.approx(1)


def test_vwap_by_hand_uses_the_latest_day_only():
    index = pd.to_datetime(["2026-12-16 15:55", "2026-12-17 09:30", "2026-12-17 09:35"])
    bars = pd.DataFrame(
        {"high": [1, 10, 20], "low": [1, 10, 20], "close": [1, 10, 20], "volume": [9, 100, 300]},
        index=index.tz_localize("America/New_York"),
    )
    assert vwap(bars) == 17.5


def test_pressure_labels():
    assert pressure_label(0.05, -0.05, 0.05, inclusive=True) == "accumulation"
    assert pressure_label(0.05, -0.05, 0.05, inclusive=False) == "neutral"
    assert pressure_label(-0.06, -0.05, 0.05, inclusive=True) == "distribution"
    assert pressure_label(None, -0.05, 0.05, inclusive=True) is None


# Risk ---------------------------------------------------------------------------


def test_beta_of_a_double_moving_copy_is_two():
    weekly = np.random.default_rng(1).normal(0, 0.02, 150)
    days = np.repeat(weekly, 5) / 5
    market, double = frame_of(np.cumprod(1 + days)), frame_of(np.cumprod(1 + 2 * days))
    assert risk.beta(double, market) == pytest.approx(2, abs=0.02)
    assert risk.beta(market, market) == pytest.approx(1)


def test_beta_matches_numpy_for_unrelated_calendars():
    """Singapore and New York bars carry different timezones and must still line up by week."""
    ours = random_bars(seed=3)
    sgx = ours.set_axis(ours.index.tz_localize(None).tz_localize("Asia/Singapore"))
    assert risk.beta(sgx, BARS) == pytest.approx(risk.beta(ours, BARS))


def test_beta_needs_a_year():
    assert risk.beta(BARS.iloc[-200:], BARS) is None


def test_max_drawdown_by_hand():
    assert risk.max_drawdown_pct(frame_of([100, 120, 90, 110, 60, 80])) == pytest.approx(50)


def test_atr_percent():
    expected = talib.ATR(H, L, C, 14)[-1] / C[-1] * 100
    assert risk.atr_pct(BARS) == pytest.approx(expected)
