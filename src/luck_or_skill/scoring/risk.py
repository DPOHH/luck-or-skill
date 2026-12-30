"""Risk: how wide the swings are. By default it sets confidence, not the overall score."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

EARNINGS_SOON = 7


@dataclass(frozen=True)
class RiskCheck:
    name: str
    points: int | None  # 0 (calm) to 3; None when it couldn't be worked out
    reading: str


@dataclass(frozen=True)
class Risk:
    checks: list[RiskCheck]
    points: float | None  # out of 12, scaled up when a check is missing

    @property
    def score(self) -> float | None:
        """10 is the calmest, 1 the riskiest."""
        return None if self.points is None else 10 - 9 * self.points / 12

    @property
    def level(self) -> str:
        if self.points is None:
            return "Unknown"
        return "Low" if self.points < 4 else "Medium" if self.points < 8 else "High"


def assess_risk(
    atr_pct: float | None,
    beta: float | None,
    drawdown_pct: float | None,
    earnings_days: int | None,
    no_earnings: bool = False,
) -> Risk:
    """`no_earnings` is for ETFs, which never report. An unknown date is a missing check."""
    if no_earnings:
        earnings = RiskCheck("Days to earnings", 0, "none (ETF)")
    else:
        earnings = _check("Days to earnings", earnings_days, _earnings_points, "{:.0f}")
    checks = [
        _check("ATR(14)", atr_pct, _atr_points, "{:.1f}% of price"),
        _check("Beta vs SPY", beta, _beta_points, "{:.2f}"),
        _check("Max drawdown, 1 year", drawdown_pct, _drawdown_points, "{:.1f}%"),
        earnings,
    ]
    known = [c.points for c in checks if c.points is not None]
    return Risk(checks, sum(known) * len(checks) / len(known) if known else None)


def _check(name: str, value: float | None, points: Callable[[float], int], show: str) -> RiskCheck:
    if value is None:
        return RiskCheck(name, None, "not available")
    return RiskCheck(name, points(value), show.format(value))


def _atr_points(x: float) -> int:
    return 0 if x < 1.5 else 1 if x < 3 else 2 if x <= 5 else 3


def _beta_points(x: float) -> int:
    return 0 if x <= 1 else 1 if x <= 1.5 else 2 if x <= 2 else 3


def _drawdown_points(x: float) -> int:
    return 0 if x < 15 else 1 if x < 30 else 2 if x <= 50 else 3


def _earnings_points(days: float) -> int:
    return 0 if days > 30 else 1 if days >= 15 else 2 if days > EARNINGS_SOON else 3
