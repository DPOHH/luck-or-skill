"""Beat the score: guess what a hidden stock did next, against the score, a coin and always "up".

It uses the same past scores as the Report card's past-price test: trend and volume only, each
worked out from what was known that day. There is no money in it, not even pretend money.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

import numpy as np
import pandas as pd

from luck_or_skill.report_card.results import HORIZONS
from luck_or_skill.scoring.overall import LEAN_DOWN, LEAN_UP

ROUNDS = 10
SHOWN = 126  # trading days on the chart before the question, about six months
AHEAD = HORIZONS[1]  # the same 20 trading days as the Report card's main test
PLAYERS = YOU, SCORE, COIN, ALWAYS_UP = "You", "The score", "A coin flip", 'Always "up"'


@dataclass(frozen=True)
class Round:
    symbol: str
    name: str
    day: date  # the last day the player can see
    score: float
    coin: bool  # True is up
    before: tuple[float, ...]  # percent away from the price on `day`, which comes last, at 0
    after: tuple[float, ...]  # the same for the days that followed

    @property
    def change(self) -> float:
        return self.after[-1]

    @property
    def went_up(self) -> bool:
        return self.change > 0

    @property
    def score_says_up(self) -> bool:
        return self.score >= LEAN_UP


@dataclass(frozen=True)
class LongRun:
    """The same question asked on every past day that could have been dealt."""

    days: int
    score_right: float  # percent
    always_up_right: float  # percent
    rose_after_low: float | None  # percent of low-score days after which the price still rose


def playable(samples: pd.DataFrame, closes: dict[str, pd.Series]) -> pd.DataFrame:
    """Past days with a clear score, enough chart before them and a known result after.

    Mixed scores are left out, because then the score has no answer to give.
    """
    parts = []
    for symbol, rows in samples.groupby("symbol") if len(samples) else ():
        if symbol not in closes:
            continue
        close = closes[symbol].to_numpy()
        later = np.full(len(close), np.nan)
        later[:-AHEAD] = (close[AHEAD:] / close[:-AHEAD] - 1) * 100
        rows = rows.assign(score=rows["partial"].round(1), change=later[rows["position"]])
        clear = (rows["score"] >= LEAN_UP) | (rows["score"] <= LEAN_DOWN)
        known = rows["change"].notna() & (rows["change"] != 0)
        parts.append(rows[clear & known & (rows["position"] >= SHOWN)])
    columns = ["symbol", "session", "position", "score", "change"]
    if not parts:
        return pd.DataFrame(columns=columns)
    return pd.concat(parts, ignore_index=True)[columns]


def deal(
    days: pd.DataFrame, closes: dict[str, pd.Series], names: dict[str, str], seed: int
) -> list[Round]:
    """Ten random days. Charts of the same stock never overlap, so none gives another away."""
    rng = np.random.default_rng(seed)
    rounds: list[Round] = []
    taken: list[tuple[str, int]] = []
    for i in rng.permutation(len(days)):
        row = days.iloc[i]
        symbol, at = row["symbol"], int(row["position"])
        if any(symbol == s and abs(at - other) <= SHOWN + AHEAD for s, other in taken):
            continue
        taken.append((symbol, at))
        close = closes[symbol].to_numpy()
        moves = (close[at - SHOWN : at + AHEAD + 1] / close[at] - 1) * 100
        rounds.append(
            Round(
                symbol=symbol,
                name=names.get(symbol) or symbol,
                day=row["session"],
                score=float(row["score"]),
                coin=bool(rng.integers(2)),
                before=tuple(moves[: SHOWN + 1].tolist()),
                after=tuple(moves[SHOWN + 1 :].tolist()),
            )
        )
        if len(rounds) == ROUNDS:
            break
    return rounds


def tally(rounds: list[Round], answers: list[bool]) -> dict[str, int]:
    """Right answers for each player, over the rounds answered so far."""
    right = dict.fromkeys(PLAYERS, 0)
    for r, answer in zip(rounds, answers, strict=False):
        says = {YOU: answer, SCORE: r.score_says_up, COIN: r.coin, ALWAYS_UP: True}
        for player, up in says.items():
            right[player] += up == r.went_up
    return right


def long_run(days: pd.DataFrame) -> LongRun | None:
    if days.empty:
        return None
    rose, says_up = days["change"] > 0, days["score"] >= LEAN_UP
    low = rose[~says_up]
    return LongRun(
        days=len(days),
        score_right=float((rose == says_up).mean() * 100),
        always_up_right=float(rose.mean() * 100),
        rose_after_low=float(low.mean() * 100) if len(low) else None,
    )
