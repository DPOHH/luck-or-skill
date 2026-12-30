"""The directional factors. Every number here has a matching line in SCORING.md."""

from __future__ import annotations

from luck_or_skill.indicators.options import OptionMetrics
from luck_or_skill.indicators.trend import MIN_BARS, AverageGroups, Trend
from luck_or_skill.indicators.volume import VolumeMetrics
from luck_or_skill.scoring.model import (
    Bands,
    Edge,
    Factor,
    Flip,
    Signal,
    banded,
    build_factor,
)

UP_DAY_PCT = 0.2
PRESSURE = ("accumulation", "distribution")
PUTS_CALLS = ("call-heavy", "put-heavy")
RVOL_HIGH, RVOL_EXTREME = 1.5, 3.0

UP_DOWN = Bands(
    (-1, -0.5, 0, 0.5, 1),
    (Edge(1 / 1.5, False), Edge(1 / 1.2, False), Edge(1.2, True), Edge(1.5, True)),
    step=0.3,
)
CMF = Bands(
    (-1, -0.5, 0, 0.5, 1),
    (Edge(-0.20, False), Edge(-0.05, False), Edge(0.05, True), Edge(0.20, True)),
    step=0.1,
)
AD_SLOPE = Bands((-1, 0, 1), (Edge(-0.05, True), Edge(0.05, False)), step=0.1)
MFI = Bands(
    (0, -1, 0, 1, 0), (Edge(20, True), Edge(45, True), Edge(55, False), Edge(80, False)), step=10
)

PUT_CALL = {
    "stock": Bands(
        (1, 0.5, 0, -0.5, -1),
        (Edge(0.5, True), Edge(0.7, True), Edge(1.0, False), Edge(1.3, False)),
        step=0.2,
    ),
    "index": Bands(
        (1, 0.5, 0, -0.5, -1),
        (Edge(0.9, True), Edge(1.2, True), Edge(1.8, False), Edge(2.2, False)),
        step=0.4,
    ),
}
SKEW = {
    "stock": Bands(
        (1, 0.5, 0, -0.5, -1),
        (Edge(0, True), Edge(0.05, True), Edge(0.20, False), Edge(0.30, False)),
        step=0.1,
    ),
    "index": Bands(
        (1, 0.5, 0, -0.5, -1),
        (Edge(0.15, True), Edge(0.25, True), Edge(0.45, False), Edge(0.55, False)),
        step=0.1,
    ),
}
UNUSUAL = Bands((-0.5, 0, 0.5), (Edge(-0.3, True), Edge(0.3, False)), step=0.5)


def technical(trend: Trend | None, missing_score: float) -> Factor:
    """Averages and oscillators count half each, as in TradingView's rating."""
    key, title = "technical", "Technical"
    if trend is None:
        reason = f"fewer than {MIN_BARS} daily bars"
        return Factor(key, title, missing_score, missing=reason)

    votes = {v.name: v.value for v in trend.average_votes}
    signals = []
    for group, names in AverageGroups.items():
        total = sum(votes[n] for n in names)
        above = sum(votes[n] > 0 for n in names)
        below = sum(votes[n] < 0 for n in names)
        lead, count = ("above", above) if above >= below else ("below", below)
        signals.append(
            Signal(
                f"{group.capitalize()} averages",
                total / len(names),
                f"Price is {lead} {count} of {len(names)} {group} trend measures",
                weight=len(names) / (2 * len(votes)),
            )
        )
    share = 1 / (2 * len(trend.oscillator_votes))
    for vote in trend.oscillator_votes:
        mood = {1: "turning up", -1: "turning down", 0: "neutral"}[vote.value]
        if vote.name in ("MACD", "Momentum 10", "ADX 14", "Ultimate Oscillator"):
            mood = {1: "positive", -1: "negative", 0: "neutral"}[vote.value]
        signals.append(
            Signal(vote.name, vote.value, f"{vote.name} is {mood} ({vote.reading:.1f})", share)
        )
    signals[0] = _with_flip(signals[0], _nearest_average(trend))
    return build_factor(key, title, signals, 1, missing_score)


def volume_pressure(m: VolumeMetrics | None, missing_score: float) -> Factor:
    key, title = "volume_pressure", "Volume & Pressure"
    if m is None:
        return Factor(key, title, missing_score, missing="no completed daily bars")
    signals = [
        _rvol(m),
        _obv(m),
        banded(
            "Up-day ÷ down-day volume",
            m.up_down_ratio,
            UP_DOWN,
            "{:.2f}".format,
            ("more volume on up days", "more volume on down days"),
        ),
        banded("CMF(20)", m.cmf, CMF, "{:+.3f}".format, PRESSURE),
        banded("A/D slope", m.ad_slope, AD_SLOPE, "{:+.3f}".format, PRESSURE),
        banded("MFI(14)", m.mfi, MFI, "{:.1f}".format, ("money flowing in", "money flowing out")),
    ]
    return build_factor(key, title, signals, 4, missing_score)


def options(
    m: OptionMetrics | None, is_index: bool, min_traded: int, missing_score: float, reason: str = ""
) -> Factor:
    key, title = "options", "Options"
    if m is None:
        return Factor(key, title, missing_score, missing=reason or "no options data")
    if m.traded < min_traded:
        reason = f"only {m.traded:,.0f} contracts traded; {min_traded:,} needed"
        return Factor(key, title, missing_score, missing=reason)
    kind = "index" if is_index else "stock"
    signals = [
        banded(
            "Put/call by volume", m.put_call_volume, PUT_CALL[kind], "{:.2f}".format, PUTS_CALLS
        ),
        banded(
            "Put/call by open interest",
            m.put_call_interest,
            PUT_CALL[kind],
            "{:.2f}".format,
            PUTS_CALLS,
        ),
        banded(
            "Put-call skew",
            m.skew,
            SKEW[kind],
            "{:+.2f}".format,
            ("little demand for protection", "heavy demand for protection"),
        ),
        banded(
            "Unusual call-put balance",
            m.unusual_balance,
            UNUSUAL,
            "{:+.2f}".format,
            ("mostly calls by premium", "mostly puts by premium"),
        ),
    ]
    return build_factor(key, title, signals, 2, missing_score)


def _rvol(m: VolumeMetrics) -> Signal:
    name = "Relative volume"
    if m.rvol_20 is None or m.day_change_pct is None:
        return Signal(name, None, f"{name}: not available")
    direction = (
        1 if m.day_change_pct >= UP_DAY_PCT else -1 if m.day_change_pct <= -UP_DAY_PCT else 0
    )
    strength = 0.0
    if m.rvol_20 > RVOL_EXTREME:
        strength = 0.5
    elif m.rvol_20 >= RVOL_HIGH:
        strength = 1.0
    day = {1: "an up day", -1: "a down day", 0: "a flat day"}[direction]
    return Signal(name, direction * strength, f"Volume {m.rvol_20:.1f}× normal on {day}")


def _obv(m: VolumeMetrics) -> Signal:
    name = "OBV trend"
    if m.obv_above_average is None or m.obv_average_rising is None:
        return Signal(name, None, f"{name}: not available")
    if m.obv_above_average and m.obv_average_rising:
        return Signal(name, 1, "OBV is rising: volume is building on up days")
    if not m.obv_above_average and not m.obv_average_rising:
        return Signal(name, -1, "OBV is falling: volume is building on down days")
    return Signal(name, 0, "OBV has no clear trend")


def _nearest_average(trend: Trend) -> Flip:
    """The moving average the price is closest to crossing, measured in typical daily moves."""
    name = min(
        (n for n in trend.averages if trend.averages[n] == trend.averages[n]),
        key=lambda n: abs(trend.distance_pct(n)),
    )
    gap = trend.distance_pct(name)
    side, cross, effect = ("above", "below", "lower") if gap > 0 else ("below", "above", "lift")
    return Flip(
        abs(gap) / max(trend.atr_pct, 0.1),
        f"Price is {abs(gap):.1f}% {side} its {name} ({trend.averages[name]:,.2f}); "
        f"a close {cross} it would {effect} the score",
    )


def _with_flip(signal: Signal, flip: Flip) -> Signal:
    return Signal(signal.name, signal.value, signal.reading, signal.weight, flip)
