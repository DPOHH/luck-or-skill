"""Does finding similar past periods say anything about the market? Run: python research/whatif_test.py

For every past period it hides that period and its neighbours, finds the most similar others by how
the figures moved, and compares their S&P 500 returns with what really happened.
"""

from __future__ import annotations

import os
from concurrent.futures import ProcessPoolExecutor
from itertools import combinations
from pathlib import Path

import numpy as np
import pandas as pd

from luck_or_skill.config import load_settings
from luck_or_skill.data.market import MarketData

ROOT = Path(__file__).resolve().parents[1]
LEVERS = ["cpi", "ppi", "gdp", "unemployment", "fed", "yield_10"]


def month_end(symbol: str) -> pd.Series:
    bars = MarketData(load_settings(ROOT)).history(symbol).df(completed_only=True)["close"]
    return bars.groupby(pd.PeriodIndex(bars.index.date, freq="M")).last()


def windows(history: pd.DataFrame, market: pd.Series, months: int) -> pd.DataFrame:
    after = history.shift(-months)
    frame = pd.concat({"start": history, "move": after - history}, axis=1)
    frame[("return", "")] = (market.shift(-months) / market - 1).reindex(history.index) * 100
    return frame


def pick(distance: np.ndarray, months: int, count: int, hide: int | None) -> list[int]:
    """The closest windows that don't overlap each other, or the hidden one."""
    chosen: list[int] = []
    for i in np.argsort(distance, kind="stable"):
        if not np.isfinite(distance[i]) or len(chosen) == count:
            break
        if hide is not None and abs(i - hide) < months:
            continue
        if all(abs(i - j) >= months for j in chosen):
            chosen.append(int(i))
    return chosen


def test(frame: pd.DataFrame, levers: list[str], months: int, count: int, weight: float) -> dict:
    frame = frame.dropna(
        subset=[(k, x) for k in ("start", "move") for x in levers] + [("return", "")]
    )
    start = frame["start"][levers].to_numpy()
    move = frame["move"][levers].to_numpy()
    start, move = start / start.std(0), move / move.std(0)
    real = frame[("return", "")].to_numpy()
    guess, base, inside, half = [], [], [], []
    for i in range(len(frame)):
        distance = (weight * (start - start[i]) ** 2 + (move - move[i]) ** 2).sum(1)
        found = np.sort(real[pick(distance, months, count, i)])
        third = count // 3
        bear, bull = found[:third].mean(), found[-third:].mean()
        guess.append(found.mean())
        far = np.abs(np.arange(len(real)) - i) >= months
        base.append(real[far].mean())
        inside.append(bear <= real[i] <= bull)
        half.append((found > 0).mean())
    guess, base = np.array(guess), np.array(base)
    big = np.abs(move).max(1) > 1  # the figure moved by more than usual
    skill = lambda m: 1 - ((real - guess)[m] ** 2).mean() / ((real - base)[m] ** 2).mean()
    return {
        "levers": "+".join(levers),
        "months": months,
        "count": count,
        "start weight": weight,
        "n": len(real),
        "skill": skill(np.full(len(real), True)),
        "skill, big moves": skill(big),
        "link": np.corrcoef(guess, real)[0, 1],
        "inside": np.mean(inside),
        "move link": np.corrcoef(move[:, 0], real)[0, 1],
    }


def main() -> None:
    history = pd.read_csv(ROOT / "src/luck_or_skill/whatif/history.csv", index_col=0)
    history.index = pd.PeriodIndex(history.index, freq="M")
    history = history[history.index >= "1962-01"]
    market = month_end("^GSPC")
    jobs = []
    for months in (3, 6, 12):
        frame = windows(history, market, months)
        sets = [[x] for x in LEVERS] + [list(p) for p in combinations(LEVERS, 2)] + [LEVERS]
        for levers in sets:
            for count in (9, 15):
                for weight in (0.25, 1.0):
                    jobs.append((frame, levers, months, count, weight))
    with ProcessPoolExecutor(max(1, (os.cpu_count() or 2) // 2)) as pool:
        table = pd.DataFrame(pool.map(test, *zip(*jobs, strict=True)))
    pd.options.display.width = 200
    pd.options.display.max_rows = 500
    single = table[~table["levers"].str.contains(r"\+")]
    print(single.round(2).to_string(index=False))
    print(
        table.assign(kind=table["levers"].str.count(r"\+") + 1)
        .groupby(["kind", "months", "count", "start weight"])[
            ["skill", "skill, big moves", "link", "inside"]
        ]
        .mean()
        .round(3)
        .to_string()
    )


if __name__ == "__main__":
    main()
