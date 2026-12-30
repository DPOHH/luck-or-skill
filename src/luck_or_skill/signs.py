"""Which way each aspect of a stock points, and whether its rating agrees.

Three of the seven aspects aren't part of the score, so this can disagree with it. It never
changes the score. The rules are in section 12 of SCORING.md.
"""

from __future__ import annotations

from dataclasses import dataclass
from statistics import median

from luck_or_skill.pipeline import Analysis
from luck_or_skill.scoring.overall import LEAN_DOWN, LEAN_UP

ASPECTS = {
    "technical": "Trend",
    "volume_pressure": "Buying",
    "options": "Options",
    "news": "News",
    "value": "Fair value",
    "analysts": "Analysts",
    "market": "Market",
}
VALUE_GAP = 10.0  # %, either side of the price
ANALYST_UP, ANALYST_DOWN = 15.0, 0.0  # targets nearly always sit above the price
MARKET_PUSHES = 2
CLEAR_LEAD = 2  # how many more signs one way than the other
OPINION = "Analyst targets"

FITS, UNCLEAR = "Rating fits", "Signs less clear"
BETTER, WORSE = "Signs better", "Signs weaker"


@dataclass(frozen=True)
class Sign:
    key: str
    way: int | None  # +1 up, 0 no clear lean, -1 down, None when there is no data
    reading: str

    @property
    def name(self) -> str:
        return ASPECTS[self.key]


@dataclass(frozen=True)
class Signs:
    signs: list[Sign]
    rating: int  # which way the score leans

    @property
    def up(self) -> list[Sign]:
        return [s for s in self.signs if s.way == 1]

    @property
    def down(self) -> list[Sign]:
        return [s for s in self.signs if s.way == -1]

    @property
    def known(self) -> int:
        return sum(s.way is not None for s in self.signs)

    @property
    def net(self) -> int:
        return len(self.up) - len(self.down)

    @property
    def way(self) -> int:
        return 1 if self.net >= CLEAR_LEAD else -1 if self.net <= -CLEAR_LEAD else 0

    @property
    def check(self) -> str:
        if self.way == self.rating:
            return FITS
        if self.way == 0:
            return UNCLEAR
        return BETTER if self.way > self.rating else WORSE


def read_signs(a: Analysis) -> Signs:
    signs = [
        Sign(f.key, None, f.missing)
        if f.missing
        else Sign(f.key, _lean(f.score), f"scores {f.score:.1f} out of 10")
        for f in a.factors
    ]
    return Signs([*signs, _value(a), _analysts(a), _market(a)], _lean(a.overall.score))


def _lean(score: float) -> int:
    score = round(score, 1)  # the number shown on screen
    return 1 if score >= LEAN_UP else -1 if score <= LEAN_DOWN else 0


def _value(a: Analysis) -> Sign:
    value = a.outlook.value if a.outlook else None
    own = [e.middle for e in value.estimates if e.name != OPINION] if value else []
    if not own or not a.price:
        return Sign("value", None, "no estimate")
    gap = (median(own) / a.price - 1) * 100
    text = f"estimate is {abs(gap):.0f}% {'above' if gap >= 0 else 'below'} the price"
    if value.warnings:
        return Sign("value", 0, f"{text}, but too unsure to count")
    return Sign("value", 1 if gap >= VALUE_GAP else -1 if gap <= -VALUE_GAP else 0, text)


def _analysts(a: Analysis) -> Sign:
    value = a.outlook.value if a.outlook else None
    target = next((e.middle for e in value.estimates if e.name == OPINION), None) if value else None
    if target is None or not a.price:
        return Sign("analysts", None, "too few analysts")
    gap = (target / a.price - 1) * 100
    text = f"average target is {abs(gap):.0f}% {'above' if gap >= 0 else 'below'} the price"
    return Sign("analysts", 1 if gap >= ANALYST_UP else -1 if gap < ANALYST_DOWN else 0, text)


def _market(a: Analysis) -> Sign:
    drivers = a.outlook.drivers if a.outlook else []
    if not drivers:
        return Sign("market", None, "no market data")
    helps, hurts = (sum(d.push == way for d in drivers) for way in (1, -1))
    net = helps - hurts
    way = 1 if net >= MARKET_PUSHES else -1 if net <= -MARKET_PUSHES else 0
    return Sign("market", way, f"{helps} of {len(drivers)} market forces help, {hurts} hurt")
