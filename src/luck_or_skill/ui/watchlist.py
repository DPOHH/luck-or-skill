"""Page 1: the watchlist, ranked by score, with a search box to add more."""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd
import streamlit as st

from luck_or_skill.config import normalise_symbol
from luck_or_skill.data.base import ProviderError
from luck_or_skill.models import Bars, Match, Missing, Quote, Result
from luck_or_skill.pipeline import Analysis
from luck_or_skill.render.markdown import badges, money, percent, when
from luck_or_skill.signs import ASPECTS, BETTER, FITS, UNCLEAR, WORSE, Sign, read_signs
from luck_or_skill.storage.watchlist import LIMIT
from luck_or_skill.ui.common import (
    analyse,
    backfill_later,
    header,
    load_economy,
    load_watchlist,
    market,
    safe,
    settings,
    watchlist,
)
from luck_or_skill.ui.parts import card, show_ring
from luck_or_skill.ui.words import SETUP_COLOURS, in_short

SPARKLINE_DAYS = 63  # about three months
MATCHES_SHOWN = 6


@dataclass(frozen=True)
class Links:
    """The pages this one points to."""

    ticker: object = None
    beginner: object = None
    whatif: object = None
    game: object = None
    report_card: object = None


def page(links: Links | None = None) -> None:
    links = links or Links()
    buckets = settings().config.scoring.buckets
    header(
        "Your watchlist",
        "Each stock gets a score from **1 to 10** that sums up today's trend, trading, options and "
        f"news. **{buckets.strong_min:g} or more** means most signs point up, "
        f"**{buckets.weak_max:g} or less** means most point down. "
        "It describes today and doesn't predict what comes next.",
        "query_stats",
    )
    _doors(links)
    _add_or_remove(links)
    rows = load_watchlist()
    if not rows:
        return
    rows.sort(key=lambda a: a.overall.score, reverse=True)
    _today(rows)
    grid = st.grid(3, min_column_width=300)
    for a in rows:
        with grid.container(key=f"card-{a.symbol}", border=True, height="stretch", gap="small"):
            _card(a, links.ticker)
    _signs(rows)
    _table(rows)


def _doors(links: Links) -> None:
    if not links.beginner or not links.whatif:
        return
    with st.container(horizontal=True):
        st.page_link(links.beginner, label="New to stocks? Start here", icon=":material/school:")
        st.page_link(
            links.whatif, label="What if inflation or rates changed?", icon=":material/science:"
        )
        if links.game:
            st.page_link(links.game, label="Can you beat the score?",
                         icon=":material/sports_esports:")  # fmt: skip
        if links.report_card:
            st.page_link(links.report_card, label="Does the score work?",
                         icon=":material/fact_check:")  # fmt: skip


# Adding and removing ----------------------------------------------------------


def _add_or_remove(links: Links) -> None:
    saved = watchlist().symbols()
    with card("search"):
        top = st.container(horizontal=True, vertical_alignment="bottom")
        text = top.text_input(
            "Add a stock or fund",
            type="search",
            placeholder="Type a name or ticker, such as Microsoft or DBS",
            icon=":material/search:",
            max_chars=40,
            key="search",
            help="Shares and ETFs listed in the US or on the Singapore Exchange. "
            f"The list holds up to {LIMIT}.",
        )
        _remove(top, saved)
        if text and text.strip():
            _matches(text.strip(), saved, links.ticker)


def _remove(place: object, saved: list[str]) -> None:
    with place.popover("Remove", icon=":material/delete:", help="Take a stock off the list"):
        symbol = st.selectbox("Stock to remove", saved, key="to_remove")
        st.caption("Its saved scores are kept, so you can add it back later.")
        st.button("Remove it", type="primary", on_click=_take_off, args=(symbol,))


def _take_off(symbol: str) -> None:
    try:
        watchlist().remove(symbol)
    except ValueError as error:
        st.toast(str(error), icon=":material/error:")
    else:
        st.toast(f"{symbol} is off your watchlist", icon=":material/check:")


@st.cache_data(ttl=3600, show_spinner=False)
def _search(text: str) -> list[Match]:
    """What fits, best first. A typed ticker the search misses is tried as it stands."""
    found = market().search(text)
    try:
        exact = normalise_symbol(text)
    except ValueError:
        return found
    if any(m.symbol == exact for m in found):
        return sorted(found, key=lambda m: m.symbol != exact)
    if found and "." not in text and "-" not in text:
        return found
    history = market().history(exact)
    if isinstance(history, Missing):
        return found
    kind = "Fund (ETF)" if history.instrument_type == "ETF" else "Share"
    return [Match(symbol=exact, name=history.name or exact, kind=kind, exchange=""), *found]


def _matches(text: str, saved: list[str], ticker_page: object) -> None:
    try:
        with st.spinner("Searching…"):
            found = _search(text)
    except ProviderError as error:
        st.error(f"The search didn't work just now: {error}")
        return
    if not found:
        st.info("Nothing found on the US or Singapore exchanges. Check the spelling, or try the "
                "company's full name.")  # fmt: skip
        return
    for m in found[:MATCHES_SHOWN]:
        row = st.container(horizontal=True, vertical_alignment="center", key=f"match-{m.symbol}")
        about = " · ".join(part for part in (m.kind, m.exchange) if part)
        row.markdown(safe(f"**{m.symbol}** · {m.name}  \n:small[:gray[{about}]]"), width="stretch")
        if m.symbol in saved:
            row.badge("On your list", icon=":material/check:", color="green")
        elif row.button("Add", icon=":material/add:", key=f"add-{m.symbol}", type="primary"):
            _add(m, ticker_page)


def _add(m: Match, ticker_page: object) -> None:
    with st.status(f"Building the full analysis of {m.symbol}…", expanded=True) as status:
        st.write("Fetching prices, options, news and company figures. This can take a minute.")
        try:
            found = analyse(m.symbol)
            gap = found.raw.history
            problem = gap.reason if isinstance(gap, Missing) else None
            if problem is None:
                watchlist().add(m.symbol)
        except Exception as error:  # noqa: BLE001 - a bad ticker mustn't break the page
            problem = str(error) if isinstance(error, ValueError) else type(error).__name__
        if problem:
            status.update(label=f"{m.symbol} wasn't added", state="error")
            st.write(safe(problem))
            return
        status.update(label=f"{m.symbol} is on your watchlist", state="complete")
    backfill_later()
    del st.session_state["search"]
    if ticker_page:
        st.switch_page(ticker_page, query_params={"symbol": m.symbol})
    st.rerun()


# The list ---------------------------------------------------------------------


def _today(rows: list[Analysis]) -> None:
    """What is worth knowing today, in at most two lines."""
    lines = []
    upcoming = load_economy().upcoming
    if upcoming:
        at = upcoming[0].at
        names = " and ".join(dict.fromkeys(r.name for r in upcoming if r.at == at))
        day = f"{at.astimezone(settings().zone):%a %d %b, %H:%M}"
        lines.append(f":material/event: **Next big economic news:** {day}, {names}")
    spikes = [a.symbol for a in rows if a.volume and a.volume.spike]
    if spikes:
        lines.append(f":material/bolt: **Trading at over twice the usual:** {', '.join(spikes)}")
    if lines:
        st.markdown("  \n".join(lines))


def _card(a: Analysis, ticker_page: object) -> None:
    history, quote, o = a.raw.history, a.raw.quote, a.overall
    bars = history if isinstance(history, Bars) else None
    colour = SETUP_COLOURS.get(o.label, "gray")
    with st.container(horizontal=True, vertical_alignment="center", wrap=False):
        show_ring(o.score, colour, o.label, 84)
        with st.container(gap="xxsmall"):
            st.markdown(safe(f"**{a.symbol}**  \n:small[{bars.name if bars else ''}]"))
            st.markdown(
                f":{colour}-badge[{o.label}]",
                help=f"Confidence in this score: **{o.confidence.lower()}**, because: "
                f"{'; '.join(o.confidence_reasons)}. Risk: **{a.risk.level.lower()}**.",
            )
    day = quote.change_pct if isinstance(quote, Quote) else None
    st.metric(
        "Price and last 3 months",
        money(a.price),
        None if day is None else percent(day),
        delta_description=None if day is None else "on the day",
        chart_data=[b.close for b in bars.bars[-SPARKLINE_DAYS:]] if bars else None,
        chart_type="area",
    )
    with st.container(height="stretch"):
        st.markdown(f":small[{' '.join(in_short(a))}]")
    if ticker_page:
        st.page_link(
            ticker_page,
            label=f"See {a.symbol} in detail",
            icon=":material/arrow_forward:",
            query_params={"symbol": a.symbol},
        )
    if isinstance(quote, Result):
        stamp = when(quote.as_of, settings().zone)
        st.caption(safe(f"Price: {quote.source}, {stamp}{badges(quote)}"))
    else:
        st.caption(safe(f"Price: **MISSING** {quote.reason}"))


ARROWS = {1: ":green[**▲**]", 0: ":gray[–]", -1: ":orange[**▼**]", None: ""}
CHECK_COLOURS = {FITS: "gray", UNCLEAR: "gray", BETTER: "green", WORSE: "orange"}


def _signs(rows: list[Analysis]) -> None:
    """Every aspect as an arrow, most upward signs first, and whether the rating agrees."""
    read = sorted(((a, read_signs(a)) for a in rows), key=lambda pair: -pair[1].net)
    with card("signs"):
        st.subheader(
            "Where do the signs point?",
            icon=":material/explore:",
            help="**Trend, Buying, Options** and **News** make up the score. **Fair value, "
            "Analysts** and **Market** don't, so they are a second opinion on the rating.",
        )
        st.markdown(
            f"{ARROWS[1]} points up, {ARROWS[-1]} points down, {ARROWS[0]} no clear lean, "
            "blank means no data. Most upward signs first."
        )
        head = ["Stock", "Up / down", *ASPECTS.values(), "Rating", "Check"]
        lines = ["| " + " | ".join(head) + " |", "|---|---|" + ":-:|" * len(ASPECTS) + "---|---|"]
        for a, signs in read:
            colour = SETUP_COLOURS.get(a.overall.label, "gray")
            cells = [
                f"**{a.symbol}**",
                f"{len(signs.up)} / {len(signs.down)}",
                *(ARROWS[s.way] for s in signs.signs),
                f":{colour}-badge[{a.overall.label}]",
                f":{CHECK_COLOURS[signs.check]}-badge[{signs.check}]",
            ]
            lines.append("| " + " | ".join(cells) + " |")
        st.markdown(safe("\n".join(lines)))
        with st.expander("Why each one points that way", icon=":material/list:"):
            for a, signs in read:
                up, down = _listed(signs.up), _listed(signs.down)
                st.markdown(safe(f"**{a.symbol}**  \n▲ {up}  \n▼ {down}"))
        st.caption(
            "These signs describe today. They haven't been tested as a forecast, and analysts "
            "tend to be hopeful."
        )


def _listed(signs: list[Sign]) -> str:
    return "; ".join(f"{s.name}: {s.reading}" for s in signs) or "none"


def _table(rows: list[Analysis]) -> None:
    with card("compare"):
        st.subheader("Compare side by side", icon=":material/table_chart:")
        st.caption("Click a heading to sort. Hover over it to see what it means.")
        score = {"min_value": 0, "max_value": 10, "format": "%.1f"}
        st.dataframe(
            pd.DataFrame([_row(a) for a in rows]),
            hide_index=True,
            placeholder="–",
            alt="Every stock on the watchlist with its scores, price, volume and risk",
            column_config={
                "Ticker": st.column_config.TextColumn(pinned=True),
                "Score": st.column_config.ProgressColumn(
                    help="The overall score. 8 or more is strong, 3 or less is weak.", **score
                ),
                "Change": st.column_config.NumberColumn(
                    format="%+.1f",
                    help="Against the last saved score from an earlier trading day. "
                    "A dash means there isn't one yet; scores are saved on days you run "
                    "this app.",
                ),
                "Setup": st.column_config.TextColumn(help="The score in words"),
                "Trend": st.column_config.ProgressColumn(
                    help="Is the price heading up or down?", color="blue", **score
                ),
                "Buying": st.column_config.ProgressColumn(
                    help="More buying or more selling?", color="blue", **score
                ),
                "Options": st.column_config.ProgressColumn(
                    help="Which way options traders lean", color="blue", **score
                ),
                "News": st.column_config.ProgressColumn(
                    help="How good or bad recent headlines sound", color="blue", **score
                ),
                "Price": st.column_config.NumberColumn(format="%,.2f"),
                "Day": st.column_config.NumberColumn(format="%+.2f%%", help="Change on the day"),
                "Volume": st.column_config.NumberColumn(
                    format="%.1f×",
                    help="Last full day's volume against its 20-day average. 1× is normal.",
                ),
                "Risk": st.column_config.TextColumn(
                    help="How bumpy the stock is. It never changes the score."
                ),
                "Confidence": st.column_config.TextColumn(help="How far to trust the score"),
                "Missing": st.column_config.TextColumn(help="Parts counted as a neutral 5"),
            },
        )


def _row(a: Analysis) -> dict:
    quote = a.raw.quote
    parts = {f.key: None if f.missing else f.score for f in a.factors}
    return {
        "Ticker": a.symbol,
        "Score": a.overall.score,
        "Change": None if a.previous is None else round(a.overall.score - a.previous[1], 1),
        "Setup": a.overall.label,
        "Trend": parts["technical"],
        "Buying": parts["volume_pressure"],
        "Options": parts["options"],
        "News": parts["news"],
        "Price": a.price,
        "Day": quote.change_pct if isinstance(quote, Quote) else None,
        "Volume": a.volume.rvol_20 if a.volume else None,
        "Risk": a.risk.level,
        "Confidence": a.overall.confidence,
        "Missing": ", ".join(a.overall.missing),
    }
