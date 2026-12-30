"""Fair-value estimates. Every assumption is listed in SCORING.md."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from statistics import median

import numpy as np
import pandas as pd

from luck_or_skill.config import ValuationConfig
from luck_or_skill.models import Fundamentals

YEARS = 10
RATE_STEP = 0.01  # the low and high cases use a discount rate one point either side
BETA_LIMITS = (0.8, 1.5)
RETURN_LIMITS = (0.15, 1.0)
MAX_REINVESTED = 0.9
MIN_ANALYSTS = 3
MIN_PE_YEARS = 3
UNUSUAL_EARNINGS = 2.0  # times the recent average, or one over it
WIDE_SPREAD = 2.0


@dataclass(frozen=True)
class Estimate:
    name: str
    low: float
    middle: float
    high: float
    basis: str


@dataclass(frozen=True)
class FairValue:
    estimates: list[Estimate]
    skipped: list[str]  # methods that couldn't be used, and why
    implied_growth: float | None  # yearly, %, that today's price needs
    warnings: list[str]

    @property
    def middle(self) -> float:
        return median(e.middle for e in self.estimates)

    @property
    def low(self) -> float:
        return min(e.middle for e in self.estimates)

    @property
    def high(self) -> float:
        return max(e.middle for e in self.estimates)


def fair_value(
    f: Fundamentals,
    closes: pd.Series,
    price: float,
    bond_yield: float | None,
    beta: float | None,
    today: date,
    config: ValuationConfig,
) -> FairValue:
    estimates, skipped = [], []
    implied = None

    ahead = next_year_earnings(f, today)
    if bond_yield is None or beta is None:
        skipped.append("Future earnings: needs the 10-year yield and beta")
    elif ahead is None:
        skipped.append("Future earnings: no usable analyst estimates")
    elif ahead[1] <= 0:
        skipped.append("Future earnings: a loss is expected")
    else:
        adjusted = min(max(0.67 * beta + 0.33, BETA_LIMITS[0]), BETA_LIMITS[1])
        rate = bond_yield + adjusted * config.equity_premium
        growth = min(max(f.next_year.average / f.this_year.average - 1, 0), config.max_growth)
        earned = _return_on_equity(f)

        def worth(earnings: float, discount: float, start: float = growth) -> float:
            return earnings_value(earnings, start, earned, discount, config.terminal_growth)

        low, middle, high = ahead
        estimates.append(
            Estimate(
                "Future earnings",
                worth(max(low, 0), rate + RATE_STEP),
                worth(middle, rate),
                worth(high, rate - RATE_STEP),
                f"next-12-month EPS {middle:.2f}, growth {growth:.0%} fading to "
                f"{config.terminal_growth:.0%}, discount rate {rate:.1%}",
            )
        )
        implied = _implied_growth(price, middle, rate, config.terminal_growth, worth)

    ratios = yearly_pe(f, closes)
    if len(ratios) < MIN_PE_YEARS:
        skipped.append(f"Its own usual P/E: fewer than {MIN_PE_YEARS} profitable years")
    elif not f.eps or f.eps <= 0:
        skipped.append("Its own usual P/E: no profit in the past 12 months")
    else:
        low, middle, high = (float(np.quantile(ratios, q)) for q in (0.25, 0.5, 0.75))
        estimates.append(
            Estimate(
                "Its own usual P/E",
                low * f.eps,
                middle * f.eps,
                high * f.eps,
                f"P/E {middle:.0f}, the middle of {len(ratios)} past years, × EPS {f.eps:.2f}",
            )
        )

    t = f.targets
    if t and t.analysts >= MIN_ANALYSTS:
        estimates.append(
            Estimate("Analyst targets", t.low, t.average, t.high, f"{t.analysts} analysts, opinion")
        )
    else:
        skipped.append(f"Analyst targets: fewer than {MIN_ANALYSTS} analysts")
    return FairValue(estimates, skipped, implied, _warnings(f, estimates))


def next_year_earnings(f: Fundamentals, today: date) -> tuple[float, float, float] | None:
    """(low, average, high) for the next 12 months, blended from two financial years."""
    if not (f.this_year and f.next_year and f.last_year_end) or f.this_year.average <= 0:
        return None
    left = ((pd.Timestamp(f.last_year_end) + pd.DateOffset(years=1)).date() - today).days / 365
    share = min(max(left, 0), 1)
    now, later = f.this_year, f.next_year
    pairs = ((now.low, later.low), (now.average, later.average), (now.high, later.high))
    low, middle, high = (share * a + (1 - share) * b for a, b in pairs)
    return low, middle, high


def earnings_value(
    earnings: float, growth: float, earned: float, rate: float, final_growth: float
) -> float:
    """Today's value of what is left for shareholders after paying for growth.

    Growth fades in a straight line to its long-run rate by year 10. Growing at g takes g ÷ return
    on equity of each year's earnings.
    """
    pace = np.linspace(growth, final_growth, YEARS)  # growth after year 1, 2, ... 10
    total = 0.0
    for year in range(1, YEARS + 1):
        paid = earnings * (1 - min(max(pace[year - 1], 0) / earned, MAX_REINVESTED))
        total += paid / (1 + rate) ** year
        if year == YEARS:
            later = earnings * (1 + final_growth) * (1 - final_growth / earned)
            total += later / (rate - final_growth) / (1 + rate) ** YEARS
        earnings *= 1 + pace[year - 1]
    return float(total)


def yearly_pe(f: Fundamentals, closes: pd.Series) -> list[float]:
    """Average price in each financial year ÷ that year's earnings per share."""
    ratios = []
    days = pd.DatetimeIndex(closes.index.date)
    for end, eps in f.yearly_eps:
        stop = pd.Timestamp(end)
        year = closes[(days > stop - pd.DateOffset(years=1)) & (days <= stop)]
        if eps > 0 and len(year) > 200:
            ratios.append(float(year.mean() / eps))
    return ratios


def _implied_growth(
    price: float, earnings: float, rate: float, final: float, worth
) -> float | None:
    """The average yearly growth over 10 years that makes the model equal today's price."""
    low, high = -0.5, 1.0
    if not worth(earnings, rate, low) < price < worth(earnings, rate, high):
        return None
    for _ in range(60):
        middle = (low + high) / 2
        if worth(earnings, rate, middle) < price:
            low = middle
        else:
            high = middle
    pace = np.linspace(low, final, YEARS)[:-1]
    return float((np.prod(1 + pace) ** (1 / len(pace)) - 1) * 100)


def _return_on_equity(f: Fundamentals) -> float:
    low, high = RETURN_LIMITS
    if not f.eps or not f.book_value or f.book_value <= 0:
        return high if f.book_value is not None and f.book_value <= 0 else low
    return min(max(f.eps / f.book_value, low), high)


def _warnings(f: Fundamentals, estimates: list[Estimate]) -> list[str]:
    found = []
    past = [eps for _, eps in f.yearly_eps]
    usual = sum(past) / len(past) if past else 0
    if f.eps and usual > 0:
        if f.eps > UNUSUAL_EARNINGS * usual:
            found.append(
                f"Earnings are {f.eps / usual:.1f}× their {len(past)}-year average. If this is a "
                "peak, these values are too high."
            )
        elif 0 < f.eps < usual / UNUSUAL_EARNINGS:
            found.append(
                f"Earnings are only {f.eps / usual:.1f}× their {len(past)}-year average. If they "
                "recover, the P/E value is too low."
            )
    middles = [e.middle for e in estimates]
    if len(middles) > 1 and min(middles) > 0 and max(middles) / min(middles) > WIDE_SPREAD:
        found.append("The methods disagree by more than 2×, so the middle value means little.")
    return found
