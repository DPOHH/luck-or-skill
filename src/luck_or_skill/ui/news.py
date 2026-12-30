"""The News page: every headline for the watchlist, newest first, plus official announcements."""

from __future__ import annotations

from dataclasses import dataclass

import streamlit as st

from luck_or_skill.models import Missing, NewsItem, utcnow
from luck_or_skill.news.score import Article, plain
from luck_or_skill.pipeline import Analysis
from luck_or_skill.render.markdown import link, source_lines
from luck_or_skill.ui.common import header, load_announcements, load_watchlist, safe, settings
from luck_or_skill.ui.parts import card
from luck_or_skill.ui.words import MOOD_COLOURS, ago

EVERYTHING, OFFICIAL = "All", "Official"
PER_PAGE = 30


@dataclass(frozen=True)
class Story:
    item: NewsItem
    tickers: tuple[str, ...]
    article: Article | None  # None for official announcements, which aren't rated


def page() -> None:
    header(
        "News",
        "Headlines about your stocks from the last 7 days, **newest first**, plus announcements "
        "from the US Federal Reserve and the Bureau of Economic Analysis. Busy stocks get so many "
        "headlines that the free list may only reach back a day.",
        "newspaper",
        "blue",
    )
    rows = load_watchlist()
    official = load_announcements()
    everything = stories(rows)
    if not isinstance(official, Missing):
        everything += [Story(item, (OFFICIAL,), None) for item in official.items]
        everything.sort(key=lambda s: s.item.published, reverse=True)

    choices = [EVERYTHING, *(a.symbol for a in rows), OFFICIAL]
    chosen = st.segmented_control(
        "Show", choices, default=EVERYTHING, required=True, key="news_about"
    )
    shown = [s for s in everything if chosen in (EVERYTHING, *s.tickers)]
    counts = {mood: sum(s.article is not None and s.article.mood == mood for s in shown)
              for mood in MOOD_COLOURS}  # fmt: skip
    mood = st.pills(
        "Only show",
        list(MOOD_COLOURS),
        format_func=lambda m: f":{MOOD_COLOURS[m]}[●] {m.capitalize()} ({counts[m]})",
        key="news_mood",
        help="How the headline sounds, judged by a program on this computer. It can be wrong.",
    )
    if mood:
        shown = [s for s in shown if s.article and s.article.mood == mood]
    _coverage(rows, chosen)
    limit = st.session_state.get("news_limit", PER_PAGE)
    with card("headlines"):
        headlines(shown[:limit], show_tickers=True)
        if len(shown) > limit and st.button(f"Show more ({len(shown) - limit} left)"):
            st.session_state["news_limit"] = limit + PER_PAGE
            st.rerun()

    with st.expander("How positive and negative are decided"):
        st.markdown(
            "A language model trained on financial text reads each headline on this computer. "
            "It sees only the headline, so it can miss sarcasm or context. Open the story before "
            "you rely on the label. Official announcements aren't rated."
        )
    sources = [a.raw.news for a in rows] + [official]
    lines = []
    for source in sources:
        name = OFFICIAL if source.symbol == "announcements" else source.symbol
        first, *notes = source_lines([source], settings().zone)
        lines += [f"- {name}{first[1:].replace('News:', '', 1)}", *notes]
    st.caption(safe("\n".join(["Sources:", *lines])))


def _coverage(rows: list[Analysis], chosen: str) -> None:
    """Says so when a ticker has no recent news, rather than leaving a silent gap."""
    quiet = [a.symbol for a in rows if not a.articles and chosen in (EVERYTHING, a.symbol)]
    if quiet:
        st.info(f"No headlines in the last 7 days: {', '.join(quiet)}")


def stories(rows: list[Analysis]) -> list[Story]:
    """One entry per story, newest first. A story about two tickers appears once."""
    found: dict[str, Story] = {}
    for a in rows:
        for article in a.articles:
            key = article.item.url
            known = found.get(key)
            tickers = (*known.tickers, a.symbol) if known else (a.symbol,)
            clearest = article
            if known and known.article.relevance >= article.relevance:
                clearest = known.article
            found[key] = Story(clearest.item, tickers, clearest)
    return sorted(found.values(), key=lambda s: s.item.published, reverse=True)


def headlines(shown: list[Story], show_tickers: bool) -> None:
    if not shown:
        st.markdown("Nothing to show yet.")
        return
    now = utcnow()
    lines = []
    for s in shown:
        facts = [ago(s.item.published, now), plain(s.item.publisher)]
        if show_tickers:
            facts.append(", ".join(s.tickers))
        if s.article and s.article.tag:
            facts.append(s.article.tag)
        mood = ""
        if s.article:
            mood = f" :{MOOD_COLOURS[s.article.mood]}-badge[{s.article.mood}]"
        text = safe(f"[{plain(s.item.headline)}]({link(s.item.url)})")
        lines.append(f"- {text}{mood}  \n  :small[:gray[{safe(' · '.join(facts))}]]")
    st.markdown("\n".join(lines))
