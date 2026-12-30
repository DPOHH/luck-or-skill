"""Plain-language text for people who are new to this. Nothing here tells anyone to buy or sell."""

from __future__ import annotations

from datetime import datetime

from luck_or_skill.pipeline import Analysis
from luck_or_skill.scoring.model import Factor
from luck_or_skill.scoring.overall import (
    LEAN_DOWN,
    LEAN_UP,
    MIXED,
    NEGATIVE,
    POSITIVE,
    STRONG,
    WEAK,
)

UP, DOWN = LEAN_UP, LEAN_DOWN  # one point either side of neutral
EARNINGS_SOON = 14  # days

# What each panel shows, by the number in its title.
PANEL_HELP = {
    1: "Where today's price sits compared with its past highs, lows and averages.",
    2: "Whether the price has been heading up or down, and how strongly.",
    3: "How many shares changed hands, and whether that is more than usual.",
    4: "Whether money has been flowing into the stock or out of it.",
    5: "What options traders are paying for. It shows their mood, not what will happen.",
    6: "The stories of the last 7 days that count most in the News score.",
    7: "How bumpy this stock is. Risk changes the confidence label, never the score.",
    8: "The strongest points for and against, taken only from the numbers on this page.",
    9: "Prices where the stock turned around before, and where it could be in four weeks.",
    10: "What is moving the wider market, and how closely this stock has followed it.",
    11: "What the business could be worth, worked out in up to three different ways.",
}
# The words each panel explains.
PANEL_WORDS = {
    1: ["All-time high", "52-week range", "SMA"],
    2: ["SMA", "Oscillator", "RSI", "MACD", "ADX"],
    3: ["Relative volume", "OBV", "VWAP"],
    4: ["Chaikin Money Flow", "Accumulation/Distribution", "Money Flow Index"],
    5: [
        "Put and call",
        "Open interest",
        "Implied volatility",
        "Skew",
        "Max pain",
        "Unusual contract",
    ],
    6: ["Sentiment", "Relevance"],
    7: ["ATR", "Beta", "Drawdown", "Earnings"],
    8: ["Bull and bear"],
    9: ["Support", "Resistance", "Likely range"],
    10: ["VIX", "Treasury yield", "Dollar index", "CPI", "PCE", "PPI", "GDP"],
    11: ["Fair value", "EPS", "P/E", "Discount rate"],
}
GLOSSARY = {
    "52-week range": "The lowest and highest prices of the past year.",
    "Accumulation/Distribution": "A running total that rises when prices close near the day's "
    "high on heavy volume.",
    "ADX": "How strong a trend is, whichever way it points. Above 20 counts as a trend.",
    "All-time high": "The highest price ever reached, adjusted for share splits.",
    "ATR": "How far the price usually moves in a day.",
    "Beta": "How much the stock tends to move when the US market moves 1%. A beta of 2 means "
    "about 2%.",
    "Bull and bear": "Bulls expect a price to rise. Bears expect it to fall.",
    "Chaikin Money Flow": "Above zero means more buying pressure over 20 days. Below zero means "
    "more selling.",
    "CPI": "Consumer price index: what households pay. Its yearly rise is the usual meaning of "
    "inflation.",
    "Discount rate": "The yearly return an investor asks for. The higher it is, the less future "
    "profit is worth today.",
    "Dollar index": "The US dollar against a group of other major currencies.",
    "Drawdown": "The biggest fall from a high point to a later low point.",
    "Earnings": "A company's profit report, usually every three months. Prices often jump on it.",
    "EPS": "Earnings per share: the profit that belongs to one share.",
    "Fair value": "An estimate of what a share is worth. It depends heavily on its assumptions.",
    "GDP": "Gross domestic product: everything a country produces. Its growth shows how fast the "
    "economy is expanding.",
    "Implied volatility": "How large a price move option buyers are paying for.",
    "Likely range": "Where the price has ended up about 2 times in 3, given how bumpy it has been.",
    "MACD": "Compares a faster and a slower average price to spot a change of direction.",
    "Max pain": "The price at which the most options would expire worthless.",
    "Money Flow Index": "A score from 0 to 100 from price and volume. Higher means more buying.",
    "OBV": "On-balance volume: adds volume on up days and subtracts it on down days.",
    "Open interest": "Option contracts that are still open.",
    "Oscillator": "An indicator that shows whether a price has moved unusually far, unusually "
    "fast.",
    "P/E": "Price divided by earnings per share: how many years of today's profit the price "
    "equals.",
    "PCE": "Another measure of inflation. The US central bank uses it for its 2% goal.",
    "PPI": "Producer price index: what producers charge, before goods reach the shops.",
    "Put and call": "A call gains when the price rises. A put gains when it falls.",
    "Relative volume": "Today's trading volume divided by its usual level. 2× means twice as busy.",
    "Relevance": "How directly a story is about this company. 1 means its headline names it.",
    "Resistance": "A price area where the stock has stopped rising before.",
    "RSI": "A score from 0 to 100. Above 70 often means it rose fast, below 30 that it fell fast.",
    "Sentiment": "How positive or negative a headline sounds, from −1 to +1. A program judges it, "
    "and it can be wrong.",
    "Skew": "How much more traders pay for protection against a fall than for a bet on a rise.",
    "SMA": "Simple moving average: the average closing price of the last 20, 50 or 200 days.",
    "Support": "A price area where the stock has stopped falling before.",
    "Treasury yield": "What the US government pays to borrow. When it rises, shares are often "
    "worth less.",
    "Unusual contract": "An option with more trades today than contracts already open, and a lot "
    "of money behind it.",
    "VIX": "How bumpy option traders expect the US market to be over the next month. High means "
    "nervous.",
    "VWAP": "The day's average price, weighted by volume.",
}
SETUP_COLOURS = {
    STRONG: "green",
    POSITIVE: "green",
    MIXED: "blue",
    NEGATIVE: "orange",
    WEAK: "orange",
}
MOOD_COLOURS = {"positive": "green", "neutral": "gray", "negative": "red"}
# Factor: what a high, middling and low score mean.
READINGS = {
    "technical": ("The price trend points up", "There is no clear price trend", "The price trend points down"),
    "volume_pressure": ("more buying than selling", "buying and selling are balanced", "more selling than buying"),
    "options": ("Options traders lean towards a rise", "Options traders show no clear lean", "Options traders lean towards a fall"),
    "news": ("recent news is mostly positive", "recent news is mixed", "recent news is mostly negative"),
}  # fmt: skip


FACTOR_HELP = {
    "technical": "Is the price heading up or down? It counts 26 common price signals.",
    "volume_pressure": "Is there more buying or more selling? It looks at how many shares trade "
    "on rising and falling days.",
    "options": "Which way do options traders lean? Only US stocks have this.",
    "news": "Do the last 7 days of headlines sound good or bad? Newer stories count more.",
}


def verdict(factor: Factor) -> tuple[str, str]:
    """(word, colour) for a factor's score."""
    if factor.missing:
        return "Missing", "gray"
    if round(factor.score, 1) >= UP:
        return "Good", "green"
    return ("Weak", "orange") if round(factor.score, 1) <= DOWN else ("Neutral", "gray")


def reading(factor: Factor) -> str | None:
    if factor.missing:
        return None
    high, middling, low = READINGS[factor.key]
    score = round(factor.score, 1)  # the number shown on screen
    return high if score >= UP else low if score <= DOWN else middling


def in_short(a: Analysis) -> list[str]:
    """The whole page in a few sentences."""
    said = {f.key: reading(f) for f in a.factors}
    lines = [
        _pair(said["technical"], said["volume_pressure"], "lately there is "),
        _pair(said["options"], said["news"], ""),
    ]
    lines = [line for line in lines if line]
    if a.earnings_days is not None and a.earnings_days <= EARNINGS_SOON:
        day = {0: "today", 1: "tomorrow"}.get(a.earnings_days, f"in {a.earnings_days} days")
        lines.append(f"The next profit report is due {day}, which can move the price sharply.")
    return lines or ["There isn't enough data to say anything about this ticker."]


def _pair(first: str | None, second: str | None, link: str) -> str:
    if second and not second.startswith("buying and"):
        second = link + second
    both = [part for part in (first, second) if part]
    text = ", and ".join(both)
    return f"{text[0].upper()}{text[1:]}." if text else ""


def ago(moment: datetime, now: datetime) -> str:
    minutes = max(int((now - moment).total_seconds() // 60), 0)
    if minutes < 1:
        return "just now"
    if minutes < 60:
        return f"{minutes} min ago"
    if minutes < 24 * 60:
        return f"{minutes // 60} h ago"
    days = minutes // (24 * 60)
    return f"{days} day{'s' if days > 1 else ''} ago"


def glossary(terms: list[str]) -> str:
    return "\n".join(f"- **{term}:** {GLOSSARY[term]}" for term in terms)
