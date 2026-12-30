"""Page 2: one ticker. A short answer first, then the detail in tabs."""

from __future__ import annotations

from collections.abc import Callable

import streamlit as st

from luck_or_skill.config import market_of, normalise_symbol
from luck_or_skill.models import Bars, Quote, Result
from luck_or_skill.outlook import RANGE_DAYS
from luck_or_skill.pipeline import Analysis
from luck_or_skill.render.markdown import (
    Panel,
    badges,
    factor_table,
    money,
    panels,
    percent,
    source_lines,
    span,
    when,
)
from luck_or_skill.scoring.model import Factor
from luck_or_skill.ui import charts, tiles
from luck_or_skill.ui.common import (
    analyse,
    backfill_later,
    header,
    load_economy,
    safe,
    settings,
    watchlist,
)
from luck_or_skill.ui.news import headlines, stories
from luck_or_skill.ui.parts import Tile, card, is_dark, show_ring, show_tiles
from luck_or_skill.ui.words import (
    FACTOR_HELP,
    PANEL_HELP,
    PANEL_WORDS,
    SETUP_COLOURS,
    glossary,
    in_short,
    verdict,
)

CHART_HEIGHT = 480
NEWEST_SHOWN = 10
CASES_PANEL = 8
# Tab name: the numbers of the panels it holds.
TABS = {
    "Summary": [CASES_PANEL],
    "Price levels": [9, 1],
    "Trend & volume": [2, 3, 4],
    "News": [6],
    "Options": [5],
    "Fair value": [11],
    "Economy": [10],
    "Risk": [7],
}
PANEL_ICONS = {
    1: "straighten",
    2: "trending_up",
    3: "bar_chart",
    4: "swap_vert",
    5: "alt_route",
    6: "newspaper",
    7: "shield",
    8: "balance",
    9: "stacked_line_chart",
    10: "public",
    11: "sell",
}
LEVEL_COLOURS = {"Low": "green", "Medium": "gray", "High": "orange"}


def page() -> None:
    header(
        "Stock",
        "Pick a stock to see its score, what is behind it, and what could change it. Hover over "
        "any :material/help: for a plain explanation.",
        "candlestick_chart",
        "blue",
    )
    symbol = _choose()
    if symbol is None:
        return
    with st.spinner(f"Loading {symbol}…"):
        a = analyse(symbol)
        economy = load_economy()

    _score(a)
    everything = {int(p.title.split(".")[0]): p for p in panels(a, settings(), economy)}
    held = zip(st.tabs(list(TABS), key=f"tabs_{symbol}"), TABS.items(), strict=True)
    for tab, (label, numbers) in held:
        with tab:
            if label == "Summary":
                _key_prices(a)
                _factors(a)
                _chart(a)
            for number in numbers:
                _panel(number, everything[number], a)
            if label == "News":
                _newest(a)


def _choose() -> str | None:
    saved = watchlist().symbols()
    asked = st.query_params.get("symbol", saved[0])
    options = list(dict.fromkeys([*saved, asked]))
    with st.container(horizontal=True, vertical_alignment="bottom"):
        picked = st.selectbox(
            "Stock",
            options,
            index=options.index(asked),
            accept_new_options=True,
            help="Pick one, or type any US ticker or SGX ticker ending in .SI",
            width=320,
        )
        try:
            symbol = normalise_symbol(picked or "")
        except ValueError as error:
            st.error(str(error))
            return None
        if symbol not in saved and st.button("Add to my watchlist", icon=":material/add:"):
            try:
                watchlist().add(symbol)
            except ValueError as error:
                st.error(str(error))
            else:
                backfill_later()
                st.toast(f"{symbol} is on your watchlist", icon=":material/check:")
    st.query_params["symbol"] = symbol
    return symbol


def _score(a: Analysis) -> None:
    o, quote = a.overall, a.raw.quote if isinstance(a.raw.quote, Quote) else None
    name = a.raw.history.name if isinstance(a.raw.history, Bars) else None
    colour = SETUP_COLOURS.get(o.label, "gray")
    with (
        card("score"),
        st.container(horizontal=True, vertical_alignment="center", gap="medium"),
    ):
        with st.container(horizontal=True, vertical_alignment="center", wrap=False, width=550):
            show_ring(o.score, colour, o.label, 110)
            with st.container(gap="xsmall"):
                st.header(safe(f"{a.symbol} · {name}" if name else a.symbol))
                st.markdown(
                    f":{colour}-badge[{o.label}] :gray-badge[{o.confidence} confidence] "
                    f":{LEVEL_COLOURS.get(a.risk.level, 'gray')}-badge[{a.risk.level} risk]",
                    help="**Confidence** says how far to trust the score. It is "
                    f"{o.confidence.lower()} because: {'; '.join(o.confidence_reasons)}.\n\n"
                    "**Risk** says how bumpy the stock is. It never changes the score.",
                )
                st.markdown(f"**In short:** {' '.join(in_short(a))}")
                change = ""
                if a.previous:
                    day, before = a.previous
                    change = f" Score {o.score - before:+.1f} since {day:%d %b}."
                st.caption(f"This sums up today's numbers. It isn't a forecast.{change}")
        with st.container(width=190, gap="xsmall"):
            unit = f", {quote.currency}" if quote and quote.currency else ""
            day = None if quote is None or quote.change_pct is None else percent(quote.change_pct)
            st.metric(
                f"Price{unit}", money(a.price), day, delta_description="on the day" if day else None
            )
            if isinstance(a.raw.quote, Result):
                stamp = when(a.raw.quote.as_of, settings().zone)
                st.caption(safe(f"{a.raw.quote.source}, {stamp}{badges(a.raw.quote)}"))
    if a.halted_days:
        st.warning(f"No trading for {a.halted_days} days. It may be halted or delisted.")
    gaps = [f"- {f.title}: {f.missing}" for f in a.factors if f.missing]
    if gaps:
        st.warning(safe("\n".join(["Missing, so counted as a neutral 5:", *gaps])))


def _factors(a: Analysis) -> None:
    with card("factors"):
        st.subheader("What makes up the score", icon=":material/donut_small:")
        st.caption("The score is the average of these four. 10 is best, 5 is neutral.")
        grid = st.grid(2, min_column_width=300)
        for f in a.factors:
            with grid.container(key=f"tile-factor-{f.key}", height="stretch", gap="xsmall"):
                _factor(f)
        with st.expander("See it as a table"):
            st.markdown(safe("\n".join(factor_table(a))))
        if a.overall.score != a.rules_overall.score:
            st.caption(f"Without the AI adjustment the score is {a.rules_overall.score:.1f}.")


def _factor(f: Factor) -> None:
    word, colour = verdict(f)
    st.markdown(
        f"**{f.title}** · **{f.score:.1f}** :{colour}-badge[{word}]", help=FACTOR_HELP[f.key]
    )
    st.progress(min(max(f.score / 10, 0.0), 1.0))
    st.caption(safe("; ".join(f.drivers) or f.missing or "No clear signal"))


def _key_prices(a: Analysis) -> None:
    """Where the price could meet support or resistance, its likely range and its fair value."""
    o = a.outlook
    if o is None:
        return
    zones, shown = o.levels, []
    for name, zone, term in (
        ("Nearest support", zones.supports[0] if zones and zones.supports else None, "Support"),
        (
            "Nearest resistance",
            zones.resistances[0] if zones and zones.resistances else None,
            "Resistance",
        ),
    ):
        edge = None if zone is None else zone.high if term == "Support" else zone.low
        meaning = "The closest area below where it stopped falling before."
        if term == "Resistance":
            meaning = "The closest area above where it stopped rising before."
        away = percent((edge / o.price - 1) * 100) if edge else ""
        shown.append(Tile(name, money(edge), away, "gray", meaning, term))
    shown.append(
        Tile(
            "Likely range, 4 weeks",
            span(o.narrow) if o.narrow else "–",
            meaning=f"Held about 2 times in 3 over {RANGE_DAYS} trading days when tested.",
            term="Likely range",
        )
    )
    if o.value:
        gap = percent((o.value.middle / o.price - 1) * 100)
        meaning = "An estimate that depends on its assumptions. See the Fair value tab."
        if o.value.warnings:
            meaning = f"Low confidence. {meaning}"
        shown.append(Tile("Fair value", money(o.value.middle), gap, "gray", meaning, "Fair value"))
    else:
        meaning = "Not available for funds, or without company figures."
        shown.append(Tile("Fair value", "–", "", "gray", meaning, "Fair value"))
    with card("prices"):
        st.subheader("Prices to know", icon=":material/push_pin:")
        st.caption("These don't change the score. The tabs show how far to trust them.")
        show_tiles("prices", shown, 4)


def _chart(a: Analysis) -> None:
    config, dark = settings().config, is_dark()
    with card("chart"):
        if market_of(a.symbol) == "us":
            st.subheader("Price chart", icon=":material/show_chart:")
            html = charts.tradingview(a.symbol, config.timezone, dark, CHART_HEIGHT)
            st.iframe(html, height=CHART_HEIGHT, alt=f"TradingView chart of {a.symbol}")
            st.markdown(safe("Chart: TradingView **[DELAYED]**. It isn't used in any score."))
            return
        history = a.raw.history
        if not isinstance(history, Bars):
            return
        st.subheader("Daily close, 1 year")
        chart = charts.price_chart(history.df(), dark)
        st.altair_chart(chart, alt=f"Daily closes of {a.symbol}")
        st.markdown(
            safe(
                f"Chart: {history.source}, as of {when(history.as_of, settings().zone)}"
                f"{badges(history)}. TradingView's free widget has no SGX data."
            )
        )


def _newest(a: Analysis) -> None:
    with card("newest"):
        st.subheader("Newest headlines", icon=":material/schedule:")
        headlines(stories([a])[:NEWEST_SHOWN], show_tickers=False)


# Panels -----------------------------------------------------------------------


def _panel(number: int, panel: Panel, a: Analysis) -> None:
    with card(f"panel-{number}"):
        title = panel.title.split(". ", 1)[1]
        st.subheader(title, icon=f":material/{PANEL_ICONS[number]}:")
        st.caption(PANEL_HELP[number])
        if number == CASES_PANEL:
            _cases(a, panel)
        else:
            if draw := VISUALS.get(number):
                draw(a)
            with st.expander("All the numbers", icon=":material/table_rows:"):
                st.markdown(safe("\n".join(panel.lines)))
                st.markdown(f"**Words used here**\n{glossary(PANEL_WORDS[number])}")
        sources = source_lines(panel.sources, settings().zone)
        if sources:
            st.caption(safe("\n".join(["Sources:", *sources])))


def _cases(a: Analysis, panel: Panel) -> None:
    good, bad = st.columns(2)
    for place, name, points, colour, icon in (
        (good, "Bull case", a.bull, "green", "trending_up"),
        (bad, "Bear case", a.bear, "orange", "trending_down"),
    ):
        with place.container(key=f"tile-{name[:4].lower()}", height="stretch"):
            st.markdown(f":{colour}-badge[:material/{icon}: {name}]")
            side = "positive" if name == "Bull case" else "negative"
            shown = points or [f"No {side} signals in today's numbers."]
            st.markdown(safe("\n".join(f"- {text}" for text in shown)))
    st.markdown("**What would change this score**")
    st.markdown(
        safe("\n".join(f"- {t}" for t in a.would_change or ["No scored readings to compare."]))
    )
    after = panel.lines.index("**What would change this score**")
    debate = panel.lines[panel.lines.index("", after) + 1 :]
    st.markdown(safe("\n".join(debate)))


def _position(a: Analysis) -> None:
    show_tiles("position", tiles.price_tiles(a))


def _trend(a: Analysis) -> None:
    show_tiles("trend", tiles.trend_tiles(a), 4)


def _volume(a: Analysis) -> None:
    show_tiles("volume", tiles.volume_tiles(a))
    if a.volume and isinstance(a.raw.history, Bars):
        chart = charts.volume_chart(a.raw.history.df(completed_only=True), is_dark())
        st.altair_chart(chart, alt="Daily volume for 60 days with its 20-day average")
        st.caption("Shares traded each day. The line is the 20-day average.")


def _pressure(a: Analysis) -> None:
    show_tiles("pressure", tiles.pressure_tiles(a))


def _options(a: Analysis) -> None:
    index_fund = a.symbol in settings().config.options.index_etfs
    show_tiles("options", tiles.option_tiles(a, index_fund))


def _news(a: Analysis) -> None:
    if not a.articles:
        st.markdown("No headlines to score in the last 7 days.")
        return
    moods = [x.mood for x in a.articles]
    news = next(f for f in a.factors if f.key == "news")
    st.markdown(
        f"**News score {news.score:.1f} / 10** :green-badge[{moods.count('positive')} positive] "
        f":gray-badge[{moods.count('neutral')} neutral] "
        f":red-badge[{moods.count('negative')} negative]"
    )
    st.markdown(safe("\n".join(f"- {line}" for line in a.news_summary)))


def _risk(a: Analysis) -> None:
    colour = LEVEL_COLOURS.get(a.risk.level, "gray")
    st.markdown(f"Overall: :{colour}-badge[{a.risk.level} risk]")
    show_tiles("risk", tiles.risk_tiles(a), 4)


def _levels(a: Analysis) -> None:
    if not a.outlook or not a.outlook.levels:
        return
    history = a.raw.history.df(completed_only=True)
    chart = charts.levels_chart(history, a.outlook.levels, a.outlook.narrow, is_dark())
    st.altair_chart(chart, alt="Closing price with support and resistance zones")
    st.caption(
        "Shaded bands are areas where the price turned before. The upright line on the right is "
        "the likely range four weeks from now. In tests these bands held no more often than "
        "random prices, so read them as a map, not a wall."
    )


def _backdrop(a: Analysis) -> None:
    if a.outlook is None:
        return
    words = {1: ("Lifts", "green"), 0: ("No clear effect", "gray"), -1: ("Pulls down", "orange")}
    terms = {"VIX": "VIX", "Dollar index": "Dollar index"}
    shown = []
    for d in a.outlook.drivers:
        word, colour = words[d.push]
        change = f"{d.change:+.2f} points" if d.in_points else percent(d.change)
        term = terms.get(d.name, "Treasury yield" if "yield" in d.name.lower() else None)
        shown.append(
            Tile(d.name, d.level, word, colour, f"{change} in 4 weeks.", term,
                 help="What bond prices suggest inflation will average.")
        )  # fmt: skip
    show_tiles("backdrop", shown, 4)
    st.caption(
        f"This is the pressure on {a.symbol} today. Over 10 years it said almost nothing about "
        "the next 4 weeks."
    )


def _value(a: Analysis) -> None:
    o = a.outlook
    if o is None or o.value is None:
        st.markdown("No fair value here. Funds have no profit of their own, and some companies "
                    "have too few figures.")  # fmt: skip
        return
    v = o.value
    gap = (v.middle / o.price - 1) * 100
    side = "above" if gap > 0 else "below"
    unsure = " :orange-badge[Low confidence]" if v.warnings else ""
    st.markdown(
        f"#### About {money(v.middle)}, {abs(gap):.0f}% {side} the price{unsure}",
        help="The average of the methods below. It depends on assumptions and forecasts.",
    )
    st.altair_chart(
        charts.value_chart(v, o.price, is_dark()), alt="Fair value range from each method"
    )
    st.caption("Each bar runs from a careful to a hopeful case. The dot is the middle.")


VISUALS: dict[int, Callable[[Analysis], None]] = {
    1: _position,
    2: _trend,
    3: _volume,
    4: _pressure,
    5: _options,
    6: _news,
    7: _risk,
    9: _levels,
    10: _backdrop,
    11: _value,
}
