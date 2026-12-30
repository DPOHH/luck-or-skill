"""Markdown output for the command line."""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime
from zoneinfo import ZoneInfo

from luck_or_skill.config import Settings, market_of
from luck_or_skill.economy.figures import SG, US, Economy, Figure
from luck_or_skill.indicators.backdrop import NAMES
from luck_or_skill.indicators.levels import Zone
from luck_or_skill.indicators.price import Extreme
from luck_or_skill.indicators.volume import pressure_label
from luck_or_skill.models import Bars, Earnings, Missing, Quote, Result
from luck_or_skill.news.score import plain
from luck_or_skill.outlook import RANGE_DAYS
from luck_or_skill.pipeline import Analysis
from luck_or_skill.report_card.card import EVERYTHING, PARTIAL, ReportCard
from luck_or_skill.report_card.results import Result as CardResult
from luck_or_skill.scoring.model import Factor
from luck_or_skill.signs import read_signs

BANNER = "Personal research tool · not financial advice"
HEADLINES_SHOWN = 10
UNUSUAL_SHOWN = 8
AGENCY_NAMES = {
    "bls": "US Bureau of Labor Statistics",
    "bea": "US Bureau of Economic Analysis",
    "nyfed": "New York Fed",
    "treasury": "US Treasury",
    "singstat": "Singapore Department of Statistics",
}
AGENCY_NOTE = (
    "BLS.gov cannot vouch for the data or analyses derived from these data after the data have "
    "been retrieved from BLS.gov."
)
KEY_FIGURES = ("cpi", "core_pce", "ppi", "gdp", "unemployment", "jobs", "fed", "yield_10")
RANGE = "52-week range:"
PARTIAL_NOTE = "Technical and Volume only, no Options or News"
KIND_NAMES = {
    "Quote": "Quote",
    "OptionChain": "Options",
    "NewsFeed": "News",
    "Earnings": "Earnings",
    "Fundamentals": "Company figures",
    "EconomicData": "Official figures",
    "ReleaseCalendar": "Release dates",
}


@dataclass(frozen=True)
class Panel:
    title: str
    lines: list[str]
    sources: list[Result | Missing]


def panels(a: Analysis, settings: Settings, economy: Economy | None = None) -> list[Panel]:
    """Every panel. The command line and the dashboard both show these."""
    raw, zone = a.raw, settings.zone
    return [
        Panel("1. Price position", _price(a), [raw.quote, raw.history]),
        Panel("2. Trend & momentum", _trend(a), [raw.history]),
        Panel("3. Volume", _volume(a), [raw.history, raw.intraday]),
        Panel("4. Buying / selling pressure", _pressure(a), [raw.history]),
        Panel("5. Options", _options(a), [raw.options]),
        Panel("6. News", _news(a, zone), [raw.news]),
        Panel("7. Risk", _risk(a), [raw.history, raw.earnings]),
        Panel("8. Bull case vs bear case", _cases(a, zone), [raw.history, raw.options, raw.news]),
        Panel("9. Support, resistance & range", _levels(a), [raw.history]),
        Panel(
            "10. Market backdrop",
            [*_backdrop(a), *_official(a, economy, zone)],
            [*(a.outlook.markets if a.outlook else []), *_agencies(a, economy)],
        ),
        Panel(
            "11. Fair value & potential",
            _value(a),
            [raw.quote, a.outlook.fundamentals] if a.outlook else [raw.quote],
        ),
    ]


def report(a: Analysis, settings: Settings, economy: Economy | None = None) -> str:
    name = a.raw.history.name if isinstance(a.raw.history, Bars) else None
    parts = [
        f"# {a.symbol}" + (f" · {name}" if name else ""),
        f"_{BANNER}_",
        _summary(a, settings),
    ]
    for panel in panels(a, settings, economy):
        sources = source_lines(panel.sources, settings.zone)
        parts.append("\n".join([f"## {panel.title}", *panel.lines, "", *sources]))
    return "\n\n".join(parts)


def scan_table(rows: list[Analysis]) -> str:
    lines = [
        f"_{BANNER}_",
        "",
        (
            "| Ticker | Score | Setup | Confidence | Technical | Volume | Options | News | Risk "
            "| Last | Day | RVOL | Signs up / down | Check |"
        ),
        "|---|---:|---|---|---:|---:|---:|---:|---|---:|---:|---:|---|---|",
    ]
    for a in sorted(rows, key=lambda a: a.overall.score, reverse=True):
        signs = read_signs(a)
        cells = [
            a.symbol,
            f"**{a.overall.score:.1f}**",
            a.overall.label,
            a.overall.confidence,
            *(f"{f.score:.1f}" + ("*" if f.missing else "") for f in a.factors),
            a.risk.level,
            money(a.price),
            percent(a.raw.quote.change_pct if isinstance(a.raw.quote, Quote) else None),
            times(a.volume.rvol_20 if a.volume else None),
            f"{len(signs.up)} / {len(signs.down)} of {signs.known}",
            signs.check,
        ]
        lines.append("| " + " | ".join(cells) + " |")
    note = (
        "Signs: how many of the four parts, fair value, analyst targets and the wider market point "
        "up or down. They describe today, and haven't been tested as a forecast."
    )
    return "\n".join([*lines, "", "\\* Missing, so it counts as a neutral 5.", "", note])


def report_card_text(card: ReportCard) -> str:
    """The partial backfill, for the command line. The dashboard also has the live scores."""
    rows = card.results(PARTIAL, "Technical + Volume", EVERYTHING)
    if not rows:
        return "No scores to compare yet."
    return "\n".join([f"_{BANNER}_", "", f"**{PARTIAL}: {PARTIAL_NOTE}**", "", *card_table(rows)])


def card_table(rows: list[CardResult]) -> list[str]:
    lines = [
        (
            "| Days later | Score bucket | Days scored | Separate periods | Average return "
            "| Against SPY | Rough margin | Beat SPY | Evidence |"
        ),
        "|---:|---|---:|---:|---:|---:|---:|---:|---|",
    ]
    for r in rows:
        margin = "–" if r.margin is None else f"± {r.margin:.1f}"
        beat = "–" if r.beat_spy is None else f"{r.beat_spy:.0f}%"
        lines.append(
            f"| {r.horizon} | {r.bucket} | {r.days:,} | {r.periods:,} | {percent(r.average)} "
            f"| {percent(r.against_spy)} | {margin} | {beat} | {r.evidence} |"
        )
    return lines


# Sections ---------------------------------------------------------------------


def factor_table(a: Analysis) -> list[str]:
    """Every sub-score with its main drivers."""
    lines = ["| Factor | Score | Main drivers |", "|---|---:|---|"]
    for f in a.factors:
        drivers = "; ".join(f.drivers) or "No clear signal"
        if f.missing:
            drivers = f"**MISSING, counted as neutral:** {f.missing}"
        if f.adjustment:
            drivers = f"{_adjustment(a, f)}. {drivers}"
        lines.append(f"| {f.title} | {f.score:.1f} | {drivers} |")
    return lines


def _summary(a: Analysis, settings: Settings) -> str:
    o, weeks = a.overall, settings.config.horizon_weeks
    lines = [
        f"## Score: {o.score:.1f} / 10 · {o.label}",
        (
            f"Horizon {weeks[0]}–{weeks[1]} weeks · Confidence **{o.confidence}** "
            f"({'; '.join(o.confidence_reasons)})"
        ),
        "",
        *factor_table(a),
    ]
    score = "–" if a.risk.score is None else f"{a.risk.score:.1f}"
    weighted = settings.config.scoring.risk.mode == "weighted"
    role = "counts towards the score" if weighted else "sets confidence, not the score"
    lines.append(f"| Risk (10 = calm) | {score} | {a.risk.level} risk; {role} |")
    if o.score != a.rules_overall.score:
        lines += ["", f"Without the AI adjustment the score is {a.rules_overall.score:.1f}."]
    if a.halted_days:
        lines += ["", f"**No trading for {a.halted_days} days.** It may be halted or delisted."]
    return "\n".join(lines)


def source_lines(sources: list[Result | Missing], zone: ZoneInfo) -> list[str]:
    """Where each piece of data came from, and when."""
    parts = []
    for source in sources:
        if isinstance(source, Missing):
            kind = NAMES.get(source.symbol, source.kind)
            agency = AGENCY_NAMES.get(source.symbol)
            reason = f"{agency}, {source.reason}" if agency else source.reason
            parts.append(f"- **MISSING** {kind}: {reason}")
            continue
        what = KIND_NAMES.get(type(source).__name__, "Source")
        if isinstance(source, Bars):
            what = "Daily bars" if source.interval == "1d" else "Intraday bars"
            what = NAMES.get(source.symbol, what)
        name = AGENCY_NAMES.get(source.source, source.source)
        parts.append(f"- {what}: {name}, as of {when(source.as_of, zone)}{badges(source)}")
        parts += [f"  - Note: {note}" for note in source.notes]
    return parts


def _price(a: Analysis) -> list[str]:
    quote, where, price, lines = a.raw.quote, a.position, a.price, []
    if isinstance(quote, Quote):
        change = percent(quote.change_pct)
        lines.append(f"Last **{money(price)} {quote.currency or ''}** ({change} on the day)")
    if where is None or price is None:
        return lines
    year_high, year_low = _raised(where.year_high, price), _lowered(where.year_low, price)
    lines += [
        "",
        "| Level | Price | Date | Price is |",
        "|---|---:|---|---:|",
        _level("All-time high", _raised(where.all_time_high, price), price),
        _level("All-time low", _lowered(where.all_time_low, price), price),
        _level("52-week high", year_high, price),
        _level("52-week low", year_low, price),
    ]
    if a.trend:
        for n in (20, 50, 200):
            average = a.trend.averages[f"SMA {n}"]
            away = percent((price / average - 1) * 100)
            lines.append(f"| {n}-day SMA | {money(average)} | – | {away} |")
    lines += [
        "",
        f"{RANGE} {range_bar(price, year_low.price, year_high.price)}",
        "",
        f"History starts {where.history_start}. Prices are split-adjusted.",
    ]
    if where.ignored_ticks:
        days = ", ".join(str(d) for d in where.ignored_ticks)
        lines.append(f"Ignored suspected bad ticks from Yahoo on: {days}.")
    return lines


def _trend(a: Analysis) -> list[str]:
    t = a.trend
    if t is None:
        return ["Not enough daily bars for the 200-day average."]

    def tally(votes: list) -> str:
        return " / ".join(str(sum(v.value == side for v in votes)) for side in (1, 0, -1))

    return [
        (
            f"Technical rating (TradingView-style vote count, not advice): **{t.label}** "
            f"({t.rating:+.2f})"
        ),
        "",
        "| Group | Up / neutral / down | Rating |",
        "|---|---|---:|",
        f"| Moving averages (15) | {tally(t.average_votes)} | {t.average_rating:+.2f} |",
        f"| Oscillators (11) | {tally(t.oscillator_votes)} | {t.oscillator_rating:+.2f} |",
        "",
        f"- SMA stack: {t.stack}",
        f"- RSI(14): {t.rsi:.1f}",
        f"- MACD: {t.macd:+.2f} vs signal {t.macd_signal:+.2f}",
        f"- ADX(14): {t.adx:.1f} ({'trending' if t.adx > 20 else 'little trend'})",
        f"- Based on the close of {a.scored_on:%d %b %Y}",
    ]


def _volume(a: Analysis) -> list[str]:
    v = a.volume
    if v is None:
        return []
    spike = " **SPIKE**" if v.spike else ""
    ratio = "no down days" if v.up_down_ratio == math.inf else decimal(v.up_down_ratio)
    trend = {(True, True): "rising", (False, False): "falling"}
    obv = trend.get((v.obv_above_average, v.obv_average_rising), "no clear trend")
    lines = [
        f"- Last full day ({a.scored_on:%d %b}): {count(v.volume)} shares",
        (
            f"- Relative volume: {times(v.rvol_20)} the 20-day average{spike}, "
            f"{times(v.rvol_50)} the 50-day"
        ),
        f"- OBV trend: {'–' if v.obv_above_average is None else obv}",
        f"- Up-day ÷ down-day volume, 50 days: {ratio}",
    ]
    if a.vwap and isinstance(a.raw.intraday, Bars):
        last, day = a.raw.intraday.bars[-1].close, a.raw.intraday.df().index[-1]
        side = "above" if last >= a.vwap else "below"
        lines.append(
            f"- VWAP on {day:%d %b}: {money(a.vwap)}; the last bar, {money(last)}, was {side} it"
        )
    if isinstance(a.raw.history, Bars) and not a.raw.history.last_bar_complete:
        lines.append("- Today's session isn't final yet, so it is left out.")
    return lines


def _pressure(a: Analysis) -> list[str]:
    v = a.volume
    if v is None:
        return []
    rows = [
        ("Chaikin Money Flow (20)", v.cmf, "{:+.3f}", (-0.05, 0.05, True)),
        ("Accumulation/Distribution slope (50)", v.ad_slope, "{:+.3f}", (-0.05, 0.05, False)),
        ("Money Flow Index (14)", v.mfi, "{:.1f}", (45, 55, False)),
    ]
    return [
        "| Indicator | Value | Reading |",
        "|---|---:|---|",
        *(
            f"| {name} | {'–' if value is None else show.format(value)} "
            f"| {pressure_label(value, *limits) or 'not available'} |"
            for name, value, show, limits in rows
        ),
    ]


def _options(a: Analysis) -> list[str]:
    m = a.options
    if m is None:
        return []
    pain = "–"
    if m.max_pain and a.price:
        away = percent((m.max_pain / a.price - 1) * 100)
        pain = f"{money(m.max_pain)} for {m.max_pain_expiry:%d %b} ({away} from price)"
    skew = "–" if m.skew is None else f"{m.skew:+.2f} ({m.skew_expiry:%d %b} expiry)"
    iv = "–" if m.iv_30 is None else f"{m.iv_30:.1%}"
    lines = [
        (
            f"- Put/call by volume {decimal(m.put_call_volume)}, "
            f"by open interest {decimal(m.put_call_interest)}"
        ),
        f"- Implied volatility, 30-day at the money: {iv}; {_iv_rank(a)}",
        f"- Put-call skew: {skew}",
        f"- Max pain: {pain}",
        f"- {count(m.traded)} contracts traded on {m.session:%d %b}",
    ]
    if not m.unusual:
        return [*lines, "- No unusual contracts"]
    shown = m.unusual[:UNUSUAL_SHOWN]
    return [
        *lines,
        "",
        f"Unusual contracts: largest {len(shown)} of {len(m.unusual)} by premium",
        "",
        "| Expiry | Strike | Type | Volume | Open interest | Premium |",
        "|---|---:|---|---:|---:|---:|",
        *(
            f"| {u.contract.expiry:%d %b %Y} | {money(u.contract.strike)} | {u.contract.side} "
            f"| {count(u.contract.volume)} | {count(u.contract.open_interest)} "
            f"| ${count(u.premium)} |"
            for u in shown
        ),
        "",
        "This data can't show whether a trade was bought or sold.",
    ]


def _iv_rank(a: Analysis) -> str:
    r = a.iv_rank
    if r is None:
        return "no reading to save today"
    if r.collecting:
        return f"rank: collecting ({r.days} of {r.needed} days)"
    rank = "–" if r.rank is None else f"{r.rank:.0f}"
    return f"rank {rank}, percentile {r.percentile:.0f} (from {r.days} days)"


def _news(a: Analysis, zone: ZoneInfo) -> list[str]:
    news = next(f for f in a.factors if f.key == "news")
    if not a.articles:
        return [f"No news score: {news.missing}."]
    cited = _cited_ids(a)
    shown = [x for x in a.articles if x.number <= HEADLINES_SHOWN or x.item.id in cited]
    return [
        f"News score: **{news.score:.1f} / 10**",
        "",
        *(f"- {line}" for line in a.news_summary),
        "",
        f"Most influential {len(shown)} of {len(a.articles)} stories:",
        "",
        "| # | Headline | Source | Time | Sentiment | Relevance | Event |",
        "|---:|---|---|---|---:|---:|---|",
        *(
            f"| {x.number} | [{plain(x.item.headline)}]({link(x.item.url)}) "
            f"| {plain(x.item.publisher)} | {x.item.published.astimezone(zone):%d %b %H:%M} "
            f"| {x.mood} {x.sentiment:+.2f} | {x.relevance:.1f} | {x.tag or '–'} |"
            for x in shown
        ),
    ]


def _risk(a: Analysis) -> list[str]:
    lines = [
        f"Risk level: **{a.risk.level}**",
        "",
        "| Check | Reading | Risk points (0–3) |",
        "|---|---:|---:|",
        *(
            f"| {c.name} | {c.reading} | {'–' if c.points is None else c.points} |"
            for c in a.risk.checks
        ),
    ]
    earnings = a.raw.earnings
    if isinstance(earnings, Earnings) and earnings.next_date:
        kind = " (estimated)" if earnings.is_estimate else ""
        lines += ["", f"Next earnings: {earnings.next_date:%d %b %Y}{kind}"]
    return lines


def _cases(a: Analysis, zone: ZoneInfo) -> list[str]:
    def bullets(items: list[str], side: str) -> list[str]:
        shown = [f"- {text}" for text in items]
        if not items:
            return [f"- _No {side} signals in today's numbers._"]
        if len(items) < 3:
            shown.append(f"- _No other {side} signals in today's numbers._")
        return shown

    return [
        "**Bull case**",
        *bullets(a.bull, "positive"),
        "",
        "**Bear case**",
        *bullets(a.bear, "negative"),
        "",
        "**What would change this score**",
        *(f"- {text}" for text in a.would_change or ["No scored readings to compare."]),
        "",
        *_debate(a, zone),
    ]


NO_OUTLOOK = ["Not available: there is no recent trading to work from."]


def _levels(a: Analysis) -> list[str]:
    o = a.outlook
    if o is None:
        return NO_OUTLOOK
    lines = []
    if o.levels:
        rows = [
            *(("Resistance", z) for z in reversed(o.levels.resistances)),
            *([("Price is in this zone", o.levels.inside)] if o.levels.inside else []),
            *(("Support", z) for z in o.levels.supports),
        ]
        lines += [
            "| Zone | Price | Away | Turns in a year | Last turn | Also there |",
            "|---|---:|---:|---:|---|---|",
            *(_zone(name, z, o.price) for name, z in rows),
            "",
        ]
        if not o.levels.resistances:
            lines.append(
                "- No resistance above: the price is over every turning point of the year."
            )
        if not o.levels.supports:
            lines.append("- No support below: the price is under every turning point of the year.")
    else:
        lines.append("- Too little history for support and resistance.")
    if o.narrow and o.wide:
        lines += [
            (
                f"- **Likely range, next {RANGE_DAYS} trading days: {span(o.narrow)}** "
                "(held about 2 times in 3 when tested)"
            ),
            f"- Wide range: {span(o.wide)} (held about 9 times in 10)",
        ]
    if o.options_range:
        lines.append(f"- What option prices imply for the same period: {span(o.options_range)}")
    lines += [
        "",
        (
            "_Tested on 10 years of NVDA, AAPL, TSLA, SPY and D05.SI, such zones held no more often than random "
            "prices the same distance away. Use them as a map of past turns, not as a barrier._"
        ),
    ]
    return lines


def _zone(name: str, z: Zone, price: float) -> str:
    edge = min(max(price, z.low), z.high)
    away = "–" if edge == price else percent((edge / price - 1) * 100)
    last = f"{z.last_turn:%d %b %Y}" if z.last_turn else "–"
    return f"| {name} | {span((z.low, z.high))} | {away} | {z.turns} | {last} | {_marks(z)} |"


def _marks(z: Zone) -> str:
    return ", ".join(z.marks) or "–"


def span(ends: tuple[float, float]) -> str:
    low, high = (money(x) for x in ends)
    return low if low == high else f"{low}–{high}"


def _backdrop(a: Analysis) -> list[str]:
    o = a.outlook
    if o is None:
        return NO_OUTLOOK
    pressure = next(f for f in a.factors if f.key == "volume_pressure")
    push = 0 if pressure.missing else 1 if pressure.score >= 6 else -1 if pressure.score <= 4 else 0
    words = {1: "lifts", 0: "no clear effect", -1: "pulls down"}
    own = {1: "buying", 0: "balanced", -1: "selling"}[push]
    own = "missing" if pressure.missing else f"{pressure.score:.1f} / 10, {own}"
    lines = [
        (
            f"| Driver | Last close | Change, 4 weeks | Link to {a.symbol} | Effect now "
            "| Large move against it | Large move in its favour |"
        ),
        "|---|---:|---:|---:|---|---:|---:|",
        f"| Buying / selling pressure | {own} | – | – | {words[push]} | – | – |",
    ]
    for d in o.drivers:
        change = f"{d.change:+.2f} points" if d.in_points else percent(d.change)
        link = "–" if d.link is None else f"{d.link:+.2f}"
        lines.append(
            f"| {d.name} | {d.level} | {change} | {link} | {words[d.push]} "
            f"| {percent(d.if_against)} | {percent(d.if_helpful)} |"
        )
    pushes = [push, *(d.push for d in o.drivers)]
    down, up = pushes.count(-1), pushes.count(1)
    side = "against" if down > up else "in favour of" if up > down else "evenly balanced for"
    return [
        *lines,
        "",
        f"**The backdrop is {side} {a.symbol}:** {down} of {len(pushes)} pull down, {up} lift.",
        "",
        (
            "- Link: how closely weekly moves match over 2 years. +1 is in step, −1 is opposite, and "
            "under 0.2 either way is too weak to count."
        ),
        (
            "- Large move: what a 4-week move bigger than 9 in 10 has usually meant for this ticker, "
            "taking each driver alone. They overlap, so don't add them up."
        ),
        "- Expected inflation is what bond prices suggest. The official figures are separate.",
        "",
        (
            "_This describes the pressure today. Over 10 years the market links said almost nothing about the next "
            "4 weeks._"
        ),
    ]


def _official(a: Analysis, economy: Economy | None, zone: ZoneInfo) -> list[str]:
    if economy is None:
        return []
    figures = [f for key in KEY_FIGURES if (f := economy.get(key))]
    lines = ["", "**The economy: latest official figures**", "", *economy_table(figures, zone)]
    if market_of(a.symbol) == "sgx":
        lines += ["", "**Singapore**", "", *economy_table(economy.of(SG), zone)]
    return [*lines, "", "_These figures are background only. They don't change the score._"]


def _agencies(a: Analysis, economy: Economy | None) -> list[Result | Missing]:
    if economy is None:
        return []
    return [s for s in economy.sources if s.symbol != "singstat" or market_of(a.symbol) == "sgx"]


def economy_table(figures: list[Figure], zone: ZoneInfo, explain: bool = False) -> list[str]:
    if not figures:
        return ["No official figures could be loaded."]
    extra = " What it is |" if explain else ""
    return [
        f"| Figure | Latest | Before | Change | For | Next update |{extra}",
        "|---|---:|---:|---|---|---|" + ("---|" if explain else ""),
        *(
            f"| {f.rule.name} | **{f.show(f.value)}** | {f.show(f.previous)} | {f.direction} "
            f"| {f.when} | {_due(f, zone)} |" + (f" {f.rule.about} |" if explain else "")
            for f in figures
        ),
    ]


def _due(f: Figure, zone: ZoneInfo) -> str:
    if f.next_release:
        return f"{f.next_release.astimezone(zone):%d %b %Y %H:%M}"
    return "every working day" if f.rule.period == "day" else "not listed yet"


def economy_text(economy: Economy, zone: ZoneInfo) -> str:
    """The whole picture, for the command line."""
    parts = ["# The economy", f"_{BANNER}_"]
    for country in (US, SG):
        table = economy_table(economy.of(country), zone, explain=True)
        parts.append("\n".join([f"## {country}", *table]))
    if economy.missing:
        parts.append(f"**MISSING:** {'; '.join(economy.missing)}")
    if economy.upcoming:
        coming = [
            f"- {r.at.astimezone(zone):%a %d %b %H:%M}: {r.name}" for r in economy.upcoming[:6]
        ]
        parts.append("\n".join(["## Coming up", *coming]))
    sources = source_lines([*economy.sources, economy.calendar], zone)
    return "\n\n".join([*parts, "\n".join([*sources, "", AGENCY_NOTE])])


def _value(a: Analysis) -> list[str]:
    o = a.outlook
    if o is None:
        return NO_OUTLOOK
    lines = []
    if isinstance(o.fundamentals, Missing):
        lines.append("No fair value: the company figures are missing.")
    elif o.fundamentals.not_applicable:
        lines.append("No fair value: this is a fund, with no earnings of its own.")
    elif o.value is None:
        lines.append("No fair value: none of the methods can be used.")
    if v := o.value:
        unsure = " (low confidence)" if v.warnings else ""
        lines += [
            (
                f"**Fair value estimate{unsure}: {money(v.middle)}**, {_gap(v.middle, o.price)} from the price. "
                f"The methods range from {money(v.low)} to {money(v.high)}."
            ),
            "",
            "| Method | Low | Middle | High | Middle against price | Based on |",
            "|---|---:|---:|---:|---:|---|",
            *(
                f"| {e.name} | {money(e.low)} | {money(e.middle)} | {money(e.high)} "
                f"| {_gap(e.middle, o.price)} | {e.basis} |"
                for e in v.estimates
            ),
            "",
            *(f"- **Caution:** {text}" for text in v.warnings),
            *(f"- Not used: {text}" for text in v.skipped),
        ]
        if v.implied_growth is not None:
            lines.append(
                f"- Today's price fits earnings changing by about {round(v.implied_growth) + 0}% a year "
                "for 10 years."
            )
        elif any(e.name == "Future earnings" for e in v.estimates):
            lines.append("- Today's price needs earnings growth outside what the model can show.")
    lines += ["", *_price_map(a), "", *_potential(a)]
    return [
        *lines,
        "",
        (
            "_An estimate built on assumptions and analysts' forecasts, not a target. It can't be "
            "tested on the past, because old forecasts aren't available for free._"
        ),
    ]


def _gap(value: float, price: float) -> str:
    return percent((value / price - 1) * 100)


def _price_map(a: Analysis) -> list[str]:
    """Every price above and below in one list, highest first."""
    o = a.outlook
    rows = [(o.price, "**Price now**")]
    if o.levels:
        rows += [(z.low, "Resistance starts") for z in o.levels.resistances]
        rows += [(z.high, "Support starts") for z in o.levels.supports]
    if o.narrow and o.wide:
        rows += [(o.narrow[1], "Top of likely range"), (o.narrow[0], "Bottom of likely range")]
        rows += [(o.wide[1], "Top of wide range"), (o.wide[0], "Bottom of wide range")]
    for d in o.drivers:
        if d.name == "VIX" and d.if_against is not None:
            rows.append((o.price * (1 + d.if_against / 100), "Usual effect of a large VIX jump"))
    if o.value:
        rows += [
            (e.middle, f"Fair value: {e.name[0].lower()}{e.name[1:]}") for e in o.value.estimates
        ]
    rows.sort(key=lambda row: row[0], reverse=True)
    return [
        "**Upside and downside from here**",
        "",
        "| Price | Away | What is there |",
        "|---:|---:|---|",
        *(
            f"| {money(price)} | {'–' if price == o.price else _gap(price, o.price)} | {text} |"
            for price, text in rows
        ),
    ]


def _potential(a: Analysis) -> list[str]:
    o = a.outlook
    if o.reward_to_risk is None:
        return []
    up, down = o.levels.resistances[0].low, o.levels.supports[0].high
    return [
        (
            f"Nearest resistance is {_gap(up, o.price)} away and nearest support {_gap(down, o.price)}: "
            f"{o.reward_to_risk:.1f}× as far up as down."
        )
    ]


def _debate(a: Analysis, zone: ZoneInfo) -> list[str]:
    d = a.debate
    if d is None:
        return [f"_AI debate: off ({a.ai_note}). Everything above is calculated by rules._"]

    def points(items: list) -> list[str]:
        return [f"- {plain(p.text)}{_numbers(a, p.cited)}" for p in items] or ["- _No case._"]

    news = next(f for f in a.factors if f.key == "news")
    return [
        "### AI debate",
        "**Bull researcher**",
        *points(d.bull),
        "",
        "**Bear researcher**",
        *points(d.bear),
        "",
        "**Risk manager**",
        *(f"- {plain(line)}" for line in d.verdict),
        "",
        f"{_adjustment(a, news)}: {plain(d.adjustment_reason)}"
        if news.adjustment
        else "No AI change to the News score.",
        "",
        (
            f"_Written by {d.model} at {when(d.as_of, zone)} from the figures and headlines in "
            f"this report. Tokens: {d.input_tokens:,} in, {d.output_tokens:,} out._"
        ),
    ]


def _adjustment(a: Analysis, news: Factor) -> str:
    """For example: News 6.4 → 6.9 (AI +0.5, headlines 3 and 7)."""
    cited = _numbers(a, a.debate.adjustment_cited).strip(" ()")
    before = news.score - news.adjustment
    return f"News {before:.1f} → {news.score:.1f} (AI {news.adjustment:+.1f}, {cited})"


def _cited_ids(a: Analysis) -> set[str]:
    d = a.debate
    if d is None:
        return set()
    return {*d.adjustment_cited, *(i for p in [*d.bull, *d.bear] for i in p.cited)}


def _numbers(a: Analysis, ids: list[str]) -> str:
    """Headline ids as the numbers used in this report, such as " (headlines 3 and 7)"."""
    current = {x.item.id: x.number for x in a.articles}
    known = sorted({current[i] for i in ids if i in current})
    words = [str(n) for n in known]
    if any(i not in current for i in ids):
        words.append("one no longer listed")
    if not words:
        return ""
    start = "headline" if len(words) == 1 else "headlines"
    listed = words[0] if len(words) == 1 else f"{', '.join(words[:-1])} and {words[-1]}"
    return f" ({start} {listed})"


# Formatting -------------------------------------------------------------------


def range_bar(price: float, low: float, high: float, width: int = 20) -> str:
    if high <= low:
        return "–"
    share = min(max((price - low) / (high - low), 0), 1)
    marker = round(share * (width - 1))
    bar = "─" * marker + "●" + "─" * (width - 1 - marker)
    return f"{money(low)} {bar} {money(high)} ({share:.0%})"


def badges(result: Result) -> str:
    return (" **[DELAYED]**" if result.delayed else "") + (" **[STALE]**" if result.stale else "")


def link(url: str) -> str:
    """A web address with the characters that would end a markdown link escaped."""
    for character in " ()|<>":
        url = url.replace(character, f"%{ord(character):02X}")
    return url


def money(value: float | None) -> str:
    if value is None:
        return "–"
    return f"{value:,.2f}" if value >= 1 else f"{value:.4f}"


def percent(value: float | None) -> str:
    return "–" if value is None else f"{value:+,.1f}%"


def decimal(value: float | None) -> str:
    return "–" if value is None else f"{value:.2f}"


def times(value: float | None) -> str:
    return "–" if value is None else f"{value:.1f}×"


def count(value: float | None) -> str:
    if value is None:
        return "–"
    for size, unit in ((1e9, "B"), (1e6, "M"), (1e3, "K")):
        if value >= size:
            return f"{value / size:.1f}{unit}"
    return f"{value:.0f}"


def when(moment: datetime, zone: ZoneInfo) -> str:
    return moment.astimezone(zone).strftime("%d %b %Y %H:%M %Z").replace("+08", "SGT")


def _raised(extreme: Extreme, price: float) -> Extreme:
    """A live price can set a new high before the daily bar shows it."""
    return Extreme(price, extreme.day) if price > extreme.price else extreme


def _lowered(extreme: Extreme, price: float) -> Extreme:
    return Extreme(price, extreme.day) if price < extreme.price else extreme


def _level(label: str, extreme: Extreme, price: float) -> str:
    day = "now" if extreme.price == price else str(extreme.day)
    return f"| {label} | {money(extreme.price)} | {day} | {percent(extreme.away_pct(price))} |"
