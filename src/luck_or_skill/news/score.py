"""Turns headlines into a News score. The rules are explained in SCORING.md, section 5."""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from difflib import SequenceMatcher

from luck_or_skill.config import NewsConfig
from luck_or_skill.models import NewsFeed, NewsItem
from luck_or_skill.news.tags import EVENT_WEIGHTS, event_tag
from luck_or_skill.scoring.model import Factor, Signal, build_factor

IN_HEADLINE, IN_SUMMARY, TAGGED_ONLY = 1.0, 0.6, 0.3
SAME_STORY = 0.85
FULL_SCALE = 0.5  # an average sentiment this strong is already extreme
NEUTRAL_BELOW = 0.2  # for labels only; the score uses the exact value

COMPANY_ENDINGS = re.compile(
    r"[\s,]+(inc|incorporated|corporation|corp|company|co|ltd|limited|plc|group|holdings?|trust|etf"
    r"|n\.?v|s\.?a|ag|se|class [a-c])\.?$",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Article:
    number: int  # 1 is the most influential
    item: NewsItem
    sentiment: float  # -1 to +1
    relevance: float
    tag: str | None
    weight: float
    copies: int  # how many near-identical headlines this one stands for

    @property
    def mood(self) -> str:
        if abs(self.sentiment) < NEUTRAL_BELOW:
            return "neutral"
        return "positive" if self.sentiment > 0 else "negative"


def rate_articles(
    feed: NewsFeed,
    names: list[str],
    sentiment: Callable[[list[str]], list[float]],
    now: datetime,
    config: NewsConfig,
) -> list[Article]:
    """Every distinct story with its weight, most influential first."""
    stories = merge_duplicates(feed.items)
    # A vendor's own sentiment is used when it gives one; otherwise the local model decides.
    unscored = [item.headline for item, _ in stories if item.sentiment is None]
    local = iter(sentiment(unscored) if unscored else [])

    rated = []
    for item, copies in stories:
        score = item.sentiment if item.sentiment is not None else next(local)
        relevance, tag = relevance_of(item, names), event_tag(item.headline)
        age_days = max((now - item.published).total_seconds() / 86400, 0)
        weight = relevance * 0.5 ** (age_days / config.half_life_days) * EVENT_WEIGHTS[tag]
        rated.append((item, score, relevance, tag, weight, copies))
    rated.sort(key=lambda r: (-r[4] * max(abs(r[1]), 0.01), r[0].id))
    return [Article(i, *r) for i, r in enumerate(rated, start=1)]


def news_factor(articles: list[Article], config: NewsConfig, missing_score: float) -> Factor:
    if not articles:
        reason = f"no headlines in the last {config.lookback_days} days"
        return Factor("news", "News", missing_score, missing=reason)
    confidence = min(len(articles) / config.min_articles, 1)
    signals = [
        Signal(
            a.item.id,
            a.sentiment / FULL_SCALE * confidence,
            f"“{plain(a.item.headline)}” ({a.mood} {a.sentiment:+.2f})",
            weight=a.weight,
            notable=a.mood != "neutral",
        )
        for a in articles
    ]
    return build_factor("news", "News", signals, 1, missing_score)


def whats_happening(articles: list[Article]) -> list[str]:
    """Three lines, built only from counts and real headlines."""
    if not articles:
        return []
    moods = Counter(a.mood for a in articles)
    direct = sum(a.relevance == IN_HEADLINE for a in articles)
    tags = Counter(a.tag for a in articles if a.tag).most_common(3)
    themes = ", ".join(f"{tag} ({n})" for tag, n in tags) or "no clear theme"
    top, oldest = articles[0], min(a.item.published for a in articles)
    return [
        (
            f"{len(articles)} stories since {oldest:%d %b}, {direct} naming it in the headline: "
            f"{moods['positive']} positive, {moods['neutral']} neutral, "
            f"{moods['negative']} negative."
        ),
        f"Main themes: {themes}.",
        f"Biggest influence: “{plain(top.item.headline)}” ({top.item.publisher}, {top.mood}).",
    ]


def merge_duplicates(items: list[NewsItem]) -> list[tuple[NewsItem, int]]:
    """Near-identical headlines become one story, dated from when it first appeared."""
    stories: list[list] = []  # [item, simplified headline, copies]
    for item in sorted(items, key=lambda i: i.published):
        text = re.sub(r"[^\w\s]", "", item.headline.lower())
        for story in stories:
            if _alike(text, story[1]):
                story[2] += 1
                break
        else:
            stories.append([item, text, 1])
    return [(item, copies) for item, _, copies in stories]


def _alike(a: str, b: str) -> bool:
    matcher = SequenceMatcher(None, a, b, autojunk=False)
    # The quick checks are upper limits, so they only skip pairs that can't match.
    return (
        matcher.real_quick_ratio() >= SAME_STORY
        and matcher.quick_ratio() >= SAME_STORY
        and matcher.ratio() >= SAME_STORY
    )


def relevance_of(item: NewsItem, names: list[str]) -> float:
    if _mentions(item.headline, names):
        return IN_HEADLINE
    return IN_SUMMARY if _mentions(item.summary, names) else TAGGED_ONLY


def names_for(symbol: str, company: str | None, aliases: list[str]) -> list[str]:
    """What a headline may call this company: short name, ticker and any configured aliases."""
    names = list(aliases)
    if company:
        short = re.sub(r"^the\s+", "", company.strip(), flags=re.IGNORECASE)
        while (shorter := COMPANY_ENDINGS.sub("", short)) != short:
            short = shorter
        names.append(re.sub(r"\.com$", "", short, flags=re.IGNORECASE))
    ticker = symbol.removesuffix(".SI")
    if len(ticker) >= 3:  # "F" or "ON" would match ordinary words
        names.append(ticker)
    return list(dict.fromkeys(n for n in names if n))


def _mentions(text: str, names: list[str]) -> bool:
    """Whole words only, starting with a capital, so "apple pie" isn't Apple."""
    for name in names:
        for match in re.finditer(rf"(?<!\w){re.escape(name)}(?!\w)", text, re.IGNORECASE):
            if not match[0][0].islower():
                return True
    return False


def plain(text: str) -> str:
    """A headline with nothing in it that could break a table or be read as markup."""
    text = re.sub(r"[<>`*\\]", "", text).replace("|", "/").replace("[", "(").replace("]", ")")
    return " ".join(text.split())
