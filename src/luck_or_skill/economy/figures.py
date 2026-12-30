"""Turns the agencies' raw series into the figures people quote, with a plain explanation."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime

from luck_or_skill.models import EconomicData, Missing, Point, Release, ReleaseCalendar

US, SG = "United States", "Singapore"
Series = dict[str, list[Point]]


@dataclass(frozen=True)
class Rule:
    key: str
    name: str
    country: str
    agency: str
    unit: str  # "%", "points" or "jobs"
    period: str  # "month", "quarter" or "day"
    about: str
    make: Callable[[Series], list[Point]]
    release: str | None = None  # its name in the release calendar


@dataclass(frozen=True)
class Figure:
    rule: Rule
    history: list[Point]  # oldest first
    next_release: datetime | None

    @property
    def value(self) -> float:
        return self.history[-1][1]

    @property
    def previous(self) -> float | None:
        return self.history[-2][1] if len(self.history) > 1 else None

    @property
    def when(self) -> str:
        return period_name(self.history[-1][0], self.rule.period)

    @property
    def direction(self) -> str:
        """Compares the figures as shown, so a change too small to see isn't called a move."""
        if self.previous is None:
            return "–"
        if self.show(self.value) == self.show(self.previous):
            return "unchanged"
        return "up" if self.value > self.previous else "down"

    def show(self, value: float | None) -> str:
        if value is None:
            return "–"
        if self.rule.unit == "jobs":
            return f"{value * 1000:+,.0f}"  # the agency counts in thousands
        text = f"{value:.{2 if self.rule.period == 'day' else 1}f}"
        if float(text) == 0:
            text = text.lstrip("-")
        return f"{text}%" if self.rule.unit == "%" else f"{text} points"


@dataclass(frozen=True)
class Economy:
    figures: list[Figure]
    missing: list[str]
    sources: list[EconomicData | Missing]
    calendar: ReleaseCalendar | Missing
    upcoming: list[Release]

    def get(self, key: str) -> Figure | None:
        return next((f for f in self.figures if f.rule.key == key), None)

    def of(self, country: str) -> list[Figure]:
        return [f for f in self.figures if f.rule.country == country]


def same(name: str) -> Callable[[Series], list[Point]]:
    return lambda series: series.get(name, [])


def over_a_year(name: str) -> Callable[[Series], list[Point]]:
    """Change against the same month a year earlier. A month with nothing to compare is left out."""

    def make(series: Series) -> list[Point]:
        points = dict(series.get(name, []))
        return [
            (day, (value / base - 1) * 100)
            for day, value in points.items()
            if (base := points.get(day.replace(year=day.year - 1)))
        ]

    return make


def over_a_month(name: str, percent: bool) -> Callable[[Series], list[Point]]:
    def make(series: Series) -> list[Point]:
        points = dict(series.get(name, []))
        found = []
        for day, value in points.items():
            before = date(day.year - (day.month == 1), (day.month - 2) % 12 + 1, 1)
            if base := points.get(before):
                found.append((day, (value / base - 1) * 100 if percent else value - base))
        return found

    return make


def gap(first: str, second: str) -> Callable[[Series], list[Point]]:
    def make(series: Series) -> list[Point]:
        other = dict(series.get(second, []))
        return [(day, v - other[day]) for day, v in series.get(first, []) if day in other]

    return make


CPI, PPI, JOBS = "Inflation (CPI)", "Producer prices (PPI)", "Jobs report"
GDP, PCE, FED = "Economic growth (GDP)", "PCE inflation", "Fed interest rate decision"
RULES = [
    Rule(
        "cpi",
        "Inflation (CPI)",
        US,
        "bls",
        "%",
        "month",
        "How much more everyday goods and services cost than a year ago.",
        over_a_year("cpi"),
        CPI,
    ),
    Rule(
        "cpi_month",
        "Inflation, latest month",
        US,
        "bls",
        "%",
        "month",
        "How much prices rose in one month, adjusted for the season.",
        over_a_month("cpi_adjusted", percent=True),
        CPI,
    ),
    Rule(
        "core_cpi",
        "Core inflation (CPI)",
        US,
        "bls",
        "%",
        "month",
        "Inflation without food and energy, whose prices jump around.",
        over_a_year("core_cpi"),
        CPI,
    ),
    Rule(
        "pce",
        "PCE inflation",
        US,
        "bea",
        "%",
        "month",
        "The inflation measure the US central bank (the Fed) aims to keep at 2%.",
        over_a_year("pce"),
        PCE,
    ),
    Rule(
        "core_pce",
        "Core PCE inflation",
        US,
        "bea",
        "%",
        "month",
        "PCE inflation without food and energy.",
        over_a_year("core_pce"),
        PCE,
    ),
    Rule(
        "ppi",
        "Producer prices (PPI)",
        US,
        "bls",
        "%",
        "month",
        "How much more producers charge than a year ago. It can reach shop prices later.",
        over_a_year("ppi"),
        PPI,
    ),
    Rule(
        "core_ppi",
        "Core producer prices",
        US,
        "bls",
        "%",
        "month",
        "Producer prices without food and energy.",
        over_a_year("core_ppi"),
        PPI,
    ),
    Rule(
        "gdp",
        "Economic growth (GDP)",
        US,
        "bea",
        "%",
        "quarter",
        "How fast the economy grew in the quarter, as a yearly pace and after inflation.",
        same("gdp"),
        GDP,
    ),
    Rule(
        "unemployment",
        "Unemployment",
        US,
        "bls",
        "%",
        "month",
        "The share of people who want a job and don't have one.",
        same("unemployment"),
        JOBS,
    ),
    Rule(
        "jobs",
        "Jobs added",
        US,
        "bls",
        "jobs",
        "month",
        "How many jobs employers added or cut in the month, outside farming.",
        over_a_month("jobs", percent=False),
        JOBS,
    ),
    Rule(
        "pay",
        "Pay growth",
        US,
        "bls",
        "%",
        "month",
        "How much average hourly pay rose over a year.",
        over_a_year("pay"),
        JOBS,
    ),
    Rule(
        "fed",
        "Fed interest rate",
        US,
        "nyfed",
        "%",
        "day",
        "The top of the range the Fed sets. It steers the cost of borrowing.",
        same("fed_high"),
        FED,
    ),
    Rule(
        "yield_10",
        "10-year Treasury yield",
        US,
        "treasury",
        "%",
        "day",
        "What the US government pays to borrow for 10 years. A higher yield tends to lower what "
        "shares are worth.",
        same("yield_10"),
    ),
    Rule(
        "yield_2",
        "2-year Treasury yield",
        US,
        "treasury",
        "%",
        "day",
        "What the US government pays to borrow for 2 years. It tends to follow expected Fed rates.",
        same("yield_2"),
    ),
    Rule(
        "curve",
        "10-year minus 2-year yield",
        US,
        "treasury",
        "points",
        "day",
        "Usually above zero. Below zero has often, but not always, come before a recession.",
        gap("yield_10", "yield_2"),
    ),
    Rule(
        "sg_cpi",
        "Inflation (CPI)",
        SG,
        "singstat",
        "%",
        "month",
        "How much more everyday goods and services cost than a year ago.",
        over_a_year("sg_cpi"),
    ),
    Rule(
        "sg_core",
        "Core inflation (MAS)",
        SG,
        "singstat",
        "%",
        "month",
        "Inflation without accommodation and private transport, which Singapore's central bank "
        "(MAS) watches.",
        same("sg_core"),
    ),
    Rule(
        "sg_gdp",
        "Economic growth (GDP)",
        SG,
        "singstat",
        "%",
        "quarter",
        "How much bigger the economy is than a year ago, after inflation.",
        same("sg_gdp"),
    ),
    Rule(
        "sg_unemployment",
        "Unemployment",
        SG,
        "singstat",
        "%",
        "quarter",
        "The share of people who want a job and don't have one.",
        same("sg_unemployment"),
    ),
]


def build_economy(
    sources: list[EconomicData | Missing], calendar: ReleaseCalendar | Missing, now: datetime
) -> Economy:
    by_agency = {s.symbol: s.series for s in sources if isinstance(s, EconomicData)}
    dates = calendar.releases if isinstance(calendar, ReleaseCalendar) else []
    upcoming = [r for r in dates if r.at > now]
    figures, missing = [], []
    for rule in RULES:
        history = sorted(rule.make(by_agency.get(rule.agency, {})))
        if not history:
            missing.append(f"{rule.name}, {rule.country}")
            continue
        due = next((r.at for r in upcoming if r.name == rule.release), None)
        figures.append(Figure(rule, history, due))
    return Economy(figures, missing, sources, calendar, upcoming)


def period_name(day: date, period: str) -> str:
    if period == "quarter":
        return f"Q{(day.month + 2) // 3} {day.year}"
    return f"{day:%b %Y}" if period == "month" else f"{day:%d %b %Y}"
