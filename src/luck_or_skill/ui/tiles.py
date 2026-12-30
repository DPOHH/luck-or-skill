"""Turns an analysis into reading tiles: a number, a verdict and a plain sentence for each."""

from __future__ import annotations

import math

from luck_or_skill.indicators.volume import pressure_label
from luck_or_skill.models import Earnings
from luck_or_skill.pipeline import Analysis
from luck_or_skill.render.markdown import count, decimal, money, percent, times
from luck_or_skill.ui.parts import Gauge, Tile

GOOD, MIXED, BAD = "green", "gray", "orange"
PRESSURE = {"accumulation": ("Buying", GOOD), "distribution": ("Selling", BAD)}
THREE = (BAD, MIXED, GOOD)


def price_tiles(a: Analysis) -> list[Tile]:
    where, price = a.position, a.price
    if where is None or price is None:
        return []
    high, low = max(where.year_high.price, price), min(where.year_low.price, price)
    top = max(where.all_time_high.price, price)
    from_top = (price / top - 1) * 100
    tiles = [
        Tile(
            "Against its record high",
            percent(from_top),
            "Near the top" if from_top > -3 else "",
            MIXED,
            f"The highest price ever is {money(top)}.",
            "All-time high",
        )
    ]
    if high > low:
        share = (price - low) / (high - low) * 100
        tiles.append(
            Tile(
                "This year's range",
                f"{share:.0f}% of the way up",
                meaning="The marker is today's price.",
                term="52-week range",
                gauge=Gauge(price, low, high, (), ("gray",), (money(low), money(high))),
            )
        )
    if a.trend:
        above = [n for n in (20, 50, 200) if price > a.trend.averages[f"SMA {n}"]]
        names = {3: ("Above all three", GOOD), 0: ("Below all three", BAD)}
        verdict, colour = names.get(len(above), ("Mixed", MIXED))
        gaps = [
            f"{n}-day {percent(_gap(price, a.trend.averages[f'SMA {n}']))}" for n in (20, 50, 200)
        ]
        tiles.append(
            Tile(
                "Against its averages",
                f"{len(above)} of 3",
                verdict,
                colour,
                "Price compared with its averages: " + ", ".join(gaps) + ".",
                "SMA",
            )
        )
    return tiles


def trend_tiles(a: Analysis) -> list[Tile]:
    t = a.trend
    if t is None:
        return []
    up = sum(v.value > 0 for v in [*t.average_votes, *t.oscillator_votes])
    down = sum(v.value < 0 for v in [*t.average_votes, *t.oscillator_votes])
    colour = GOOD if t.rating > 0.1 else BAD if t.rating < -0.1 else MIXED
    fast = "Rose fast" if t.rsi > 70 else "Fell fast" if t.rsi < 30 else "Normal"
    rising = t.macd > t.macd_signal
    return [
        Tile(
            "Signals added up",
            f"{up} up, {down} down",
            "Points up" if colour == GOOD else "Points down" if colour == BAD else "Mixed",
            colour,
            "26 common price signals each vote up, down or neutral.",
            help="TradingView counts votes in the same way. It describes the trend and isn't "
            "advice.",
            gauge=Gauge(t.rating, -1, 1, (-0.1, 0.1), THREE, ("All down", "All up")),
        ),
        Tile(
            "Speed of the move (RSI)",
            f"{t.rsi:.0f}",
            fast,
            MIXED if fast == "Normal" else "blue",
            "Under 30 it fell fast, over 70 it rose fast. Either can last.",
            "RSI",
            gauge=Gauge(t.rsi, 0, 100, (30, 70), ("orange", "gray", "green"), ("0", "100")),
        ),
        Tile(
            "Change of direction (MACD)",
            "Picking up" if rising else "Slowing",
            "Up" if rising else "Down",
            GOOD if rising else BAD,
            "Whether recent moves are stronger or weaker than the ones before.",
            "MACD",
        ),
        Tile(
            "Strength of the trend (ADX)",
            f"{t.adx:.0f}",
            "Clear trend" if t.adx > 20 else "Little trend",
            "blue" if t.adx > 20 else MIXED,
            "How strong the trend is, whichever way it points.",
            "ADX",
            gauge=Gauge(t.adx, 0, 60, (20,), ("gray", "green"), ("No trend", "Strong")),
        ),
    ]


def volume_tiles(a: Analysis) -> list[Tile]:
    v = a.volume
    if v is None:
        return []
    tiles = []
    if v.rvol_20 is not None:
        busy = v.rvol_20
        verdict = (
            "Very busy"
            if v.spike
            else "Busy"
            if busy > 1.2
            else "Quiet"
            if busy < 0.8
            else "Normal"
        )
        tiles.append(
            Tile(
                "How busy trading was",
                times(busy),
                verdict,
                "blue" if busy > 1.2 else MIXED,
                f"{count(v.volume)} shares, against its 20-day average.",
                "Relative volume",
                gauge=Gauge(
                    busy, 0, 3, (0.8, 1.2, 2), ("gray", "gray", "green", "orange"), ("None", "3×")
                ),
            )
        )
    if v.up_down_ratio is not None:
        ratio = v.up_down_ratio
        shown = "All on up days" if ratio == math.inf else times(ratio)
        tiles.append(
            Tile(
                "Up days against down days",
                shown,
                "More on up days"
                if ratio > 1.1
                else "More on down days"
                if ratio < 0.9
                else "Even",
                GOOD if ratio > 1.1 else BAD if ratio < 0.9 else MIXED,
                "Shares traded on rising days divided by those on falling days, 50 days.",
                help="Heavy trading on rising days suggests more eager buyers.",
            )
        )
    sides = (v.obv_above_average, v.obv_average_rising)
    if None not in sides:
        trend = {(True, True): ("Rising", GOOD), (False, False): ("Falling", BAD)}
        name, colour = trend.get(sides, ("Unclear", MIXED))
        tiles.append(
            Tile("Running total (OBV)", name, "", colour, "Adds volume on up days and takes it "
                 "away on down days.", "OBV")
        )  # fmt: skip
    return tiles


def pressure_tiles(a: Analysis) -> list[Tile]:
    v = a.volume
    if v is None:
        return []
    rows = [
        ("Money flow (CMF)", v.cmf, "{:+.2f}", (-0.05, 0.05, True), (-0.4, 0.4),
         "Over 20 days. Above zero means more buying.", "Chaikin Money Flow"),
        ("Build-up (A/D)", v.ad_slope, "{:+.2f}", (-0.05, 0.05, False), (-0.4, 0.4),
         "Over 50 days. Rising means prices close near their highs on heavy volume.",
         "Accumulation/Distribution"),
        ("Money index (MFI)", v.mfi, "{:.0f}", (45, 55, False), (0, 100),
         "Over 14 days. Above 55 means more buying.", "Money Flow Index"),
    ]  # fmt: skip
    tiles = []
    for name, value, show, limits, ends, meaning, term in rows:
        if value is None:
            tiles.append(Tile(name, "–", "Not available", MIXED, meaning, term))
            continue
        verdict, colour = PRESSURE.get(pressure_label(value, *limits), ("Balanced", MIXED))
        strip = Gauge(value, *ends, limits[:2], THREE, ("Selling", "Buying"))
        tiles.append(Tile(name, show.format(value), verdict, colour, meaning, term, gauge=strip))
    return tiles


def option_tiles(a: Analysis, index_fund: bool) -> list[Tile]:
    m = a.options
    if m is None:
        return []
    tiles = []
    if m.put_call_volume is not None:
        meaning = "Puts traded for every call. Puts gain when the price falls."
        if index_fund:
            meaning += " Funds like this usually have more puts, bought as insurance."
        tiles.append(
            Tile("Falls against rises (put/call)", decimal(m.put_call_volume), "", MIXED,
                 meaning, "Put and call",
                 gauge=Gauge(m.put_call_volume, 0, 2, (), ("gray",), ("All calls", "2 puts per call")))
        )  # fmt: skip
    if m.iv_30 is not None:
        tiles.append(
            Tile(
                "Expected swing",
                f"{m.iv_30 * math.sqrt(1 / 12):.0%} a month",
                meaning=f"What option prices imply, up or down. As a yearly rate: {m.iv_30:.0%}.",
                term="Implied volatility",
            )
        )
    if m.skew is not None:
        fear = m.skew > 0
        tiles.append(
            Tile(
                "Price of protection (skew)",
                f"{m.skew:+.2f}",
                "Falls cost more" if fear else "Rises cost more",
                MIXED,
                "Compares the price of protection with the price of a bet on a rise.",
                "Skew",
            )
        )
    if m.unusual:
        tiles.append(
            Tile(
                "Unusual contracts",
                str(len(m.unusual)),
                meaning="New, large trades. The data can't show if they were bought or sold.",
                term="Unusual contract",
            )
        )
    if m.max_pain and a.price:
        tiles.append(
            Tile(
                "Max pain",
                money(m.max_pain),
                meaning=f"{percent(_gap(m.max_pain, a.price))} from the price, for options ending "
                f"{m.max_pain_expiry:%d %b}.",
                term="Max pain",
            )
        )
    return tiles


def risk_tiles(a: Analysis) -> list[Tile]:
    names = {
        "ATR(14)": ("Usual daily move", "ATR", "As a share of the price."),
        "Beta vs SPY": ("Follows the market by", "Beta", "1 moves like the US market, 2 twice as much."),
        "Max drawdown, 1 year": ("Biggest fall this year", "Drawdown", "From a high to a later low."),
        "Days to earnings": ("Days to the profit report", "Earnings", "Prices often jump on the day."),
    }  # fmt: skip
    levels = {0: ("Calm", GOOD), 1: ("Some", MIXED), 2: ("High", BAD), 3: ("Very high", "red")}
    tiles = []
    for check in a.risk.checks:
        name, term, meaning = names[check.name]
        if term == "Earnings" and isinstance(a.raw.earnings, Earnings) and a.raw.earnings.next_date:
            guess = " (estimated)" if a.raw.earnings.is_estimate else ""
            meaning = f"Due {a.raw.earnings.next_date:%d %b %Y}{guess}. {meaning}"
        verdict, colour = levels.get(check.points, ("Not available", MIXED))
        value = check.reading.removesuffix(" of price")
        if check.points is None:
            value = "–"
        tiles.append(Tile(name, value, verdict, colour, meaning, term))
    return tiles


def _gap(value: float, base: float) -> float:
    return (value / base - 1) * 100
