"""The Economy page: official figures, what they mean and when the next ones are due."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from luck_or_skill.economy.figures import SG, US, Economy, Figure
from luck_or_skill.render.markdown import AGENCY_NOTE, source_lines
from luck_or_skill.ui import charts
from luck_or_skill.ui.common import header, load_economy, safe, settings
from luck_or_skill.ui.parts import card, is_dark
from luck_or_skill.whatif.stories import where

HEADLINES = {
    "cpi": "Inflation (CPI)",
    "gdp": "Economic growth (GDP)",
    "unemployment": "Unemployment",
    "fed": "Fed interest rate",
}
COMING_SHOWN = 8
TREND_POINTS = 24  # two years of monthly figures


def page() -> None:
    header(
        "Economy",
        "The official figures that move whole markets, taken straight from the agencies that "
        "publish them. They are background only and **don't change any score**.",
        "public",
        "green",
    )
    with st.spinner("Loading official figures…"):
        economy = load_economy()
    _headlines(economy)
    if economy.missing:
        st.warning(f"Missing just now: {'; '.join(economy.missing)}")
    _history(economy)
    for country in (US, SG):
        with card(country.replace(" ", "-").lower()):
            st.subheader(country, icon=":material/flag:")
            _table(economy.of(country), country)
    _coming_up(economy)
    sources = source_lines([*economy.sources, economy.calendar], settings().zone)
    st.caption(safe("\n".join(["Sources:", *sources, "", AGENCY_NOTE])))


def _headlines(economy: Economy) -> None:
    grid = st.grid(len(HEADLINES), min_column_width=220)
    for key, name in HEADLINES.items():
        f = economy.get(key)
        with grid.container(key=f"card-{key}", border=True, height="stretch", gap="small"):
            if f is None:
                st.metric(name, "–")
                continue
            st.metric(
                name,
                f.show(f.value),
                f"{f.show(f.previous)} before",
                delta_color="off",
                delta_arrow={"up": "up", "down": "down"}.get(f.direction, "off"),
                help=f.rule.about,
                chart_data=[value for _, value in f.history[-TREND_POINTS:]],
            )
            st.caption(f"{f.when}: {where(key, f.value)}")


def _table(figures: list[Figure], country: str) -> None:
    if not figures:
        st.markdown("No official figures could be loaded.")
        return
    zone = settings().zone
    st.dataframe(
        pd.DataFrame(
            [
                {
                    "Figure": f.rule.name,
                    "Latest": f.show(f.value),
                    "Before": f.show(f.previous),
                    "Moved": f.direction,
                    "Recent trend": [value for _, value in f.history[-TREND_POINTS:]],
                    "For": f.when,
                    "Next update": f"{f.next_release.astimezone(zone):%d %b, %H:%M}"
                    if f.next_release
                    else "every working day"
                    if f.rule.period == "day"
                    else "not listed yet",
                    "What it is": f.rule.about,
                }
                for f in figures
            ]
        ),
        hide_index=True,
        alt=f"Official figures for {country}",
        column_config={
            "Figure": st.column_config.TextColumn(pinned=True),
            "Before": st.column_config.TextColumn(help="The figure published before this one"),
            "Recent trend": st.column_config.LineChartColumn(
                help=f"Up to the last {TREND_POINTS} figures"
            ),
            "For": st.column_config.TextColumn(help="The period the figure describes"),
            "Next update": st.column_config.TextColumn(help="In your time"),
            "What it is": st.column_config.TextColumn(width="large"),
        },
    )


def _history(economy: Economy) -> None:
    if not economy.figures:
        return
    with card("history"):
        st.subheader("How it has changed", icon=":material/show_chart:")
        names = {f"{f.rule.name}, {f.rule.country}": f for f in economy.figures}
        f = names[st.selectbox("Figure", list(names))]
        st.caption(f.rule.about)
        st.altair_chart(charts.figure_chart(f, is_dark()), alt=f"{f.rule.name} over time")


def _coming_up(economy: Economy) -> None:
    with card("coming"):
        st.subheader("Coming up", icon=":material/event:")
        st.caption("Prices often move sharply in the minutes after these come out.")
        if not economy.upcoming:
            st.markdown("No dates could be loaded.")
            return
        zone = settings().zone
        st.markdown(
            "\n".join(
                f"- **{r.at.astimezone(zone):%a %d %b %Y, %H:%M}** {r.name}"
                for r in economy.upcoming[:COMING_SHOWN]
            )
        )
        st.caption("US releases only, in your time. Agencies add next year's dates when ready.")
