"""The only things the AI gets to see: calculated figures as text, and headlines."""

from __future__ import annotations

from luck_or_skill.indicators.options import OptionMetrics
from luck_or_skill.indicators.price import PricePosition
from luck_or_skill.indicators.trend import Trend
from luck_or_skill.news.score import Article, plain
from luck_or_skill.scoring.model import Factor
from luck_or_skill.scoring.overall import Overall
from luck_or_skill.scoring.risk import Risk

SUMMARY_LENGTH = 240


def fact_sheet(
    name: str,
    overall: Overall,
    factors: list[Factor],
    risk: Risk,
    close: float | None,
    position: PricePosition | None,
    trend: Trend | None,
    options: OptionMetrics | None,
    earnings_days: int | None,
    would_change: list[str],
) -> str:
    lines = [
        f"Company: {plain(name)}",
        (
            f"Overall score {overall.score:.1f} out of 10 ({overall.label}). "
            f"Confidence {overall.confidence}: {'; '.join(overall.confidence_reasons)}."
        ),
        "Scores run from 1 (bearish) to 10 (bullish); 5 is neutral.",
    ]
    for f in factors:
        if f.missing:
            lines.append(f"{f.title} score: missing, counted as neutral ({f.missing}).")
            continue
        lines.append(f"{f.title} score {f.score:.1f}.")
        if f.key == "news":
            continue  # the headlines follow separately
        for share, signal in f.contributions:
            side = "bullish" if share > 0 else "bearish" if share < 0 else "neutral"
            lines.append(f"- {signal.reading} [{side}]")

    if close is not None:
        lines.append(f"Last daily close {close:,.2f}.")
        if position:
            lines += [
                f"{label} {level.price:,.2f} on {level.day}; price is {_from(close, level.price)} it."
                for label, level in (
                    ("All-time high", position.all_time_high),
                    ("52-week high", position.year_high),
                    ("52-week low", position.year_low),
                )
                if level.price > 0
            ]
    if trend:
        lines += [
            f"{n}-day average {trend.averages[f'SMA {n}']:,.2f}; "
            f"price is {_from(trend.close, trend.averages[f'SMA {n}'])} it."
            for n in (20, 50, 200)
        ]
        lines.append(f"RSI {trend.rsi:.1f}. ADX {trend.adx:.1f}.")
    if options:
        if options.iv_30:
            lines.append(f"30-day implied volatility {options.iv_30:.1%}.")
        if options.max_pain:
            lines.append(f"Max pain {options.max_pain:,.2f} for {options.max_pain_expiry}.")
    lines.append(f"Risk level {risk.level}.")
    lines += [f"- {c.name}: {c.reading}" for c in risk.checks]
    if earnings_days is not None:
        lines.append(f"Next earnings in {earnings_days} days.")
    lines += ["Nearest thresholds:", *(f"- {text}" for text in would_change)]
    return "\n".join(lines)


def headline_lines(articles: list[Article]) -> dict[str, str]:
    """Headline id to text, in the order the report numbers them."""
    return {
        a.item.id: (
            f"{plain(a.item.headline)} | {plain(a.item.publisher)}, {a.item.published:%d %b} "
            f"| rules: {a.mood} | {plain(a.item.summary)[:SUMMARY_LENGTH]}"
        )
        for a in articles
    }


def _from(price: float, level: float) -> str:
    gap = (price / level - 1) * 100
    return f"{abs(gap):.1f}% {'above' if gap >= 0 else 'below'}"
