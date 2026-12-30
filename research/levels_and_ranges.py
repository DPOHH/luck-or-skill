"""Tests the support and resistance zones, the likely range and the market backdrop on past data.

Run it with: .venv/Scripts/python research/levels_and_ranges.py
The results are quoted in SCORING.md and beside the panels.
"""

from concurrent.futures import ProcessPoolExecutor
from random import Random

import numpy as np
import pandas as pd

from luck_or_skill.config import load_settings
from luck_or_skill.data.cache import Database
from luck_or_skill.data.market import MarketData
from luck_or_skill.indicators.backdrop import NAMES, drivers
from luck_or_skill.indicators.levels import find_levels, likely_range, yearly_volatility
from luck_or_skill.indicators.series import atr

DAYS, AHEAD, AFTER_TOUCH = 2520, 20, 10


def did_it_hold(frame, start, level, side, size):
    """After the first touch: True if the price moved away by one ATR before breaking by one."""
    close, high, low = (frame[c].to_numpy() for c in ("close", "high", "low"))
    for i in range(start + 1, start + 1 + AHEAD):
        if (low[i] <= level) if side == "support" else (high[i] >= level):
            for j in range(i, min(i + AFTER_TOUCH + 1, len(close))):
                top, bottom = (close[j], close[j]) if j == i else (high[j], low[j])
                up, down = top >= level + size, bottom <= level - size
                if up and down:
                    return None
                if up or down:
                    return up == (side == "support")
            return None
    return None


def one_ticker(job):
    symbol, frame, markets = job
    random, sizes, rows = Random(1), atr(frame).to_numpy(), []
    close = frame["close"].to_numpy()
    for t in range(len(frame) - DAYS, len(frame) - AHEAD, 3):
        known = frame.iloc[max(0, t - 400) : t + 1]
        price, size = close[t], sizes[t]
        levels = find_levels(known, price)
        for side, zones in (("support", levels.supports), ("resistance", levels.resistances)):
            if not zones:
                continue
            level = zones[0].high if side == "support" else zones[0].low
            away = abs(price - level) / size
            rows.append((symbol, side, "zone", did_it_hold(frame, t, level, side, size)))
            for _ in range(3):
                gap = max(away + random.uniform(-1.5, 1.5), 0.05) * size
                other = price - gap if side == "support" else price + gap
                rows.append((symbol, side, "random", did_it_hold(frame, t, other, side, size)))
        later = close[t + AHEAD]
        for name, width in (("narrow range", 1), ("wide range", 2)):
            low, high = likely_range(price, yearly_volatility(known), AHEAD, width)
            rows.append((symbol, "range", name, low <= later <= high))
    leans = []
    for t in range(len(frame) - DAYS, len(frame) - AHEAD, AHEAD):
        day = frame.index[t].date()
        known = {s: f[f.index.date < day] for s, f in markets.items()}
        found = drivers(frame.iloc[max(0, t - 800) : t + 1], known)
        change = np.log(close[t + AHEAD] / close[t]) * 100
        leans.append((symbol, sum(d.push for d in found), change))
    return rows, leans


def main():
    settings = load_settings()
    market = MarketData(settings, Database(settings.database))
    markets = {s: market.history(s).df(completed_only=True) for s in NAMES}
    jobs = [
        (s, market.history(s).df(completed_only=True), markets) for s in settings.config.watchlist
    ]
    with ProcessPoolExecutor(len(jobs)) as pool:
        results = list(pool.map(one_ticker, jobs))
    tests = pd.DataFrame(
        [row for rows, _ in results for row in rows], columns=["symbol", "side", "kind", "held"]
    ).dropna()
    tests["held"] = tests["held"].astype(float)
    print(tests.groupby(["side", "kind"])["held"].agg(["mean", "count"]).round(3))
    print(tests.groupby(["symbol", "side", "kind"])["held"].mean().unstack([1, 2]).round(2))

    lean = pd.DataFrame(
        [x for _, rows in results for x in rows], columns=["symbol", "lean", "next"]
    )
    lean["next"] -= lean.groupby("symbol")["next"].transform("mean")
    print(lean.groupby(np.sign(lean["lean"]))["next"].agg(["mean", "std", "count"]).round(2))
    print(
        "Link between the backdrop and the next 4 weeks:", round(lean["lean"].corr(lean["next"]), 3)
    )


if __name__ == "__main__":
    main()
