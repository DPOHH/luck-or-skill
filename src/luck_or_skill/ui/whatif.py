"""The What if page: change an official figure and see what markets did when it moved like that."""

from __future__ import annotations

from statistics import median

import pandas as pd
import streamlit as st

from luck_or_skill.models import Missing
from luck_or_skill.render.markdown import money, percent, source_lines
from luck_or_skill.ui import charts
from luck_or_skill.ui.common import (
    KEEP_SECONDS,
    header,
    load_economy,
    load_prices,
    load_watchlist,
    safe,
    settings,
)
from luck_or_skill.ui.parts import card, is_dark
from luck_or_skill.whatif.model import (
    COUNT,
    HORIZONS,
    LEVERS,
    MARKET,
    OTHERS,
    THIRD,
    Lever,
    Outcome,
    current,
    for_ticker,
    month_end,
    moved,
    official_history,
    season,
    similar,
)
from luck_or_skill.whatif.stories import PRESETS, story, where

FIRST = "Inflation cools to 2%"
MOODS = {
    "bear": ("Bear case", "orange"),
    "middle": ("Middle", "gray"),
    "bull": ("Bull case", "green"),
}
ICONS = {
    "Shoppers": "shopping_cart",
    "Borrowers": "home",
    "Savers": "savings",
    "Investors": "show_chart",
}
ENOUGH = 8  # periods another market needs before its result is shown


def page() -> None:
    header(
        "What if?",
        "Change a figure below. This page finds the most similar times since 1962 and shows "
        "**what the US market really did**, in a good, a middling and a bad case. It is history, "
        "not a forecast, and it doesn't change any score.",
        "science",
        "violet",
    )
    with st.spinner("Loading official figures…"):
        now = current(load_economy())
    if not now:
        st.warning("The official figures can't be loaded just now, so there is nothing to change.")
        return
    then, months = _controls(now)
    moves = moved(now, then)
    if not moves:
        st.info("Everything is at today's value. Change at least one figure to see what happened.")
        return
    with st.spinner("Looking through 60 years of history…"):
        outcome = _outcome(tuple(sorted(moves.items())), months)
    if isinstance(outcome, Missing):
        st.warning(f"The S&P 500's history can't be loaded just now: {outcome.reason}")
        return
    if outcome is None:
        st.warning("There isn't enough history to compare with.")
        return
    _question(moves, months)
    _result(outcome, months)
    _meaning(moves)
    _your_stocks(outcome, months)
    _details(outcome, months)


@st.cache_data(ttl=KEEP_SECONDS, show_spinner=False)
def _outcome(moves: tuple, months: int) -> Outcome | Missing | None:
    prices = load_prices(MARKET)
    if isinstance(prices, Missing):
        return prices
    others = {name: load_prices(symbol) for symbol, name in OTHERS.items()}
    others = {n: month_end(f) for n, f in others.items() if not isinstance(f, Missing)}
    history = official_history(load_economy())
    return similar(dict(moves), months, history, month_end(prices), others)


# Controls ---------------------------------------------------------------------


def _key(lever: Lever) -> str:
    return f"whatif_{lever.key}"


def _apply(now: dict[str, float], preset: str | None) -> None:
    """Put every figure back to today's value, then make the preset's changes."""
    changes = PRESETS.get(preset, {})
    for lever in LEVERS.values():
        if lever.key not in now:
            continue
        value = now[lever.key]
        if lever.key in changes:
            how, amount = changes[lever.key]
            value = amount if how == "to" else value + amount
        st.session_state[_key(lever)] = _allowed(lever, value)


def _allowed(lever: Lever, value: float) -> float:
    return round(min(max(value, lever.low), lever.high), _places(lever))


def _places(lever: Lever) -> int:
    return 2 if lever.step == 0.25 else 1


def _controls(now: dict[str, float]) -> tuple[dict[str, float], int]:
    figures = load_economy()
    if not any(_key(lever) in st.session_state for lever in LEVERS.values()):
        _apply(now, FIRST)
    with card("controls"):
        st.subheader("Change the economy", icon=":material/tune:")
        st.caption("Pick a ready-made example, or type your own numbers.")
        with st.container(horizontal=True, gap="small"):
            for name in PRESETS:
                st.button(name, on_click=_apply, args=(now, name))
            st.button(
                "Back to today",
                icon=":material/restart_alt:",
                type="tertiary",
                on_click=_apply,
                args=(now, None),
            )
        then = {}
        grid = st.grid(3, min_column_width=220)
        for lever in LEVERS.values():
            if lever.key not in now:
                continue
            figure, places = figures.get(lever.key), _places(lever)
            st.session_state.setdefault(_key(lever), _allowed(lever, now[lever.key]))
            with grid.container(key=f"tile-lever-{lever.key}", height="stretch", gap="xsmall"):
                value = st.number_input(
                    f"{lever.name}, %",
                    lever.low * 1.0,
                    lever.high * 1.0,
                    step=lever.step,
                    format=f"%.{places}f",
                    key=_key(lever),
                    help=figure.rule.about,
                    persist_state="session",
                )
                then[lever.key] = value
                today = round(now[lever.key], places)
                gap = value - today
                change = ""
                if abs(gap) >= 0.05:
                    arrow = "arrow_upward" if gap > 0 else "arrow_downward"
                    change = f" :violet-badge[:material/{arrow}: {abs(gap):.{places}f} points]"
                else:
                    then[lever.key] = now[lever.key]
                st.markdown(f"Now **{today:.{places}f}%**{change}")
                st.caption(f"{value:.{places}f}% is {where(lever.key, value)}.")
        months = st.segmented_control(
            "Over how long?",
            HORIZONS,
            default=6,
            required=True,
            format_func=lambda n: f"{n} months",
            key="whatif_months",
            help="The figures move to your values over this time, and the market's result is "
            "measured over the same time.",
        )
    return then, months


# Results ----------------------------------------------------------------------


def _question(moves: dict[str, tuple[float, float]], months: int) -> None:
    parts = []
    for key, (start, end) in moves.items():
        places, verb = _places(LEVERS[key]), "rose" if end > start else "fell"
        name = {"cpi": "inflation", "ppi": "producer price inflation", "gdp": "economic growth",
                "unemployment": "unemployment", "fed": "the Fed's rate",
                "yield_10": "the 10-year yield"}[key]  # fmt: skip
        parts.append(f"{name} {verb} from **{start:.{places}f}%** to **{end:.{places}f}%**")
    listed = parts[0] if len(parts) == 1 else f"{', '.join(parts[:-1])} and {parts[-1]}"
    st.markdown(f"### What if {listed} within {months} months?")


def _result(outcome: Outcome, months: int) -> None:
    with card("result"):
        st.subheader(f"What the market did in the {COUNT} most similar times")
        if outcome.unseen:
            st.warning(
                f"{' and '.join(outcome.unseen)} has never moved this far in {months} months "
                "since 1962. The times below are the nearest there are, but they were milder."
            )
        elif outcome.loose:
            st.warning("Nothing in history matches this closely, so treat the result as loose.")
        explain = {
            "bear": (outcome.bear, outcome.usual_bear, f"Average of the {THIRD} worst results"),
            "middle": (outcome.middle, outcome.usual_middle, "Half did better, half did worse"),
            "bull": (outcome.bull, outcome.usual_bull, f"Average of the {THIRD} best results"),
        }
        grid = st.grid(3, min_column_width=200)
        for key, (value, usual, about) in explain.items():
            name, colour = MOODS[key]
            with grid.container(key=f"tile-case-{key}", height="stretch", gap="xsmall"):
                st.markdown(f":{colour}-badge[{name}]", help=f"{about} of the S&P 500.")
                st.markdown(f"## {percent(value)}")
                st.caption(f"Any {months} months since 1962: {percent(usual)}")
        st.markdown(
            f"The S&P 500 rose in **{outcome.up} of {len(outcome.episodes)}** of these times. "
            f"Over any {months} months since 1962 it rose about "
            f"{outcome.usual_up * 10:.0f} times in 10."
        )
        st.altair_chart(
            charts.outcome_chart(outcome, is_dark()),
            alt="S&P 500 result in each similar period, from worst to best",
        )
        bad = sum(e.recession for e in outcome.worst)
        good = sum(e.recession for e in outcome.best)
        hint = (
            f" {bad} of the {THIRD} worst happened around a US recession, against {good} of the "
            f"{THIRD} best." if bad > good else ""
        )  # fmt: skip
        st.caption(f"Each dot is one real period. Hover over it to see when it was.{hint}")
        st.markdown(
            ":material/lightbulb: **How far to trust this:** a little. When this method was tested "
            "on the past, the real result landed between the bear and bull case about 2 times in "
            "3. But knowing a figure's move in advance hardly improved the guess: by under "
            "10% at best, and not at all for several figures."
        )


def _meaning(moves: dict[str, tuple[float, float]]) -> None:
    with card("meaning"):
        st.subheader("Why, and what it means for you", icon=":material/psychology:")
        st.caption("This is how it usually works. Real life is messier.")
        tabs = st.tabs([LEVERS[key].name for key in moves], key="whatif_meaning")
        for tab, (key, (start, end)) in zip(tabs, moves.items(), strict=True):
            s = story(key, start, end)
            with tab:
                st.markdown(" :material/arrow_forward: ".join(f"**{x}**" for x in s.steps))
                good, bad = st.columns(2)
                good.success(f"**Why shares could rise.** {s.bull}", icon=":material/trending_up:")
                bad.warning(f"**Why shares could fall.** {s.bear}", icon=":material/trending_down:")
                grid = st.grid(4, min_column_width=200)
                for who, text in s.people.items():
                    with grid.container(key=f"tile-{key}-{who}", height="stretch", gap="xsmall"):
                        st.markdown(f":material/{ICONS[who]}: **{who}**")
                        st.markdown(f":small[{text}]")


def _your_stocks(outcome: Outcome, months: int) -> None:
    with card("stocks"):
        st.subheader("Your watchlist, roughly", icon=":material/format_list_bulleted:")
        st.caption(
            "Each stock's usual link with the US market (its beta) times the market cases above. "
            "It ignores everything special about the company, so real results will differ a lot."
        )
        rows = []
        for a in load_watchlist():
            if a.beta is None or a.price is None:
                continue
            bear, middle, bull = for_ticker(outcome, a.beta)
            rows.append(
                {
                    "Ticker": a.symbol,
                    "Beta": a.beta,
                    "Bear": bear,
                    "Middle": middle,
                    "Bull": bull,
                    "Price now": a.price,
                    "Bear to bull price": f"{money(a.price * (1 + bear / 100))} to "
                    f"{money(a.price * (1 + bull / 100))}",
                }
            )
        if not rows:
            st.markdown("No stock has enough history for this yet.")
            return
        show = {"format": "%+.1f%%"}
        st.dataframe(
            pd.DataFrame(rows),
            hide_index=True,
            alt="Rough bear, middle and bull case for each stock on the watchlist",
            column_config={
                "Beta": st.column_config.NumberColumn(
                    format="%.2f", help="1 moves like the US market, 2 moves twice as much"
                ),
                "Bear": st.column_config.NumberColumn(
                    "Bear case", help=f"After {months} months, in the bad times", **show
                ),
                "Middle": st.column_config.NumberColumn(help="The middle result", **show),
                "Bull": st.column_config.NumberColumn(
                    "Bull case", help="In the good times", **show
                ),
                "Price now": st.column_config.NumberColumn(format="%,.2f"),
                "Bear to bull price": st.column_config.TextColumn(
                    help="What those changes would make of today's price"
                ),
            },
        )


def _details(outcome: Outcome, months: int) -> None:
    with st.expander("See every similar time", icon=":material/history:"):
        rows = []
        for e in outcome.episodes:
            row = {"From": season(e.first), "To": season(e.last)}
            for key, (start, end) in e.moves.items():
                places = _places(LEVERS[key])
                row[LEVERS[key].name] = f"{start:.{places}f}% → {end:.{places}f}%"
            rows.append(
                row
                | {"S&P 500": e.market}
                | {name: e.others.get(name) for name in OTHERS.values()}
                | {"Recession": "Yes" if e.recession else "–"}
            )
        change = st.column_config.NumberColumn(format="%+.1f%%")
        st.dataframe(
            pd.DataFrame(rows),
            hide_index=True,
            placeholder="–",
            column_config={name: change for name in ("S&P 500", *OTHERS.values())},
            alt="Every similar period with the figures and market results",
        )
        st.caption("Most similar first. A dash means that market has no data that far back.")
        middles = []
        for name in OTHERS.values():
            values = [e.others[name] for e in outcome.episodes if name in e.others]
            if len(values) >= ENOUGH:
                middles.append(
                    f"- {name}: middle result {percent(median(values))}, from {len(values)} times"
                )
        if middles:
            st.markdown("**Other markets in the same times**\n" + "\n".join(middles))
    with st.expander("How this works", icon=":material/info:"):
        st.markdown(
            f"""1. It takes today's official figures and the ones you typed.
2. It goes through every stretch of {months} months since 1962 and compares where each changed \
figure started and how far it moved. Figures you leave alone play no part.
3. It keeps the {COUNT} closest stretches that don't overlap, and shows what the S&P 500 did.

- The S&P 500's change leaves out dividends, so real returns were a little higher.
- The world has changed since 1962, and {COUNT} times is a small sample.
- Markets react to surprises. A change that everyone already expects may do little.
- It looks at what happened over the same months, not at what the figure caused."""
        )
    sources = [s for s in load_economy().sources if s.symbol != "singstat"]
    lines = source_lines(sources, settings().zone)
    lines.append("- Market history: yfinance, finished months only")
    st.caption(safe("\n".join(["Sources:", *lines])))
