"""The building blocks every page is made of: cards, score rings, gauges and reading tiles."""

from __future__ import annotations

import math
from collections.abc import Iterable
from dataclasses import dataclass
from html import escape

import streamlit as st

from luck_or_skill.ui.words import GLOSSARY

# Theme colours again, for drawings and backgrounds the theme file can't reach.
LIGHT = {
    "ink": "#21323b",
    "muted": "#55707b",
    "card": "#ffffff",
    "soft": "#f1f6f8",
    "track": "#dfe9ec",
    "line": "#d9e4e8",
    "green": "#1f8a56",
    "orange": "#c96a12",
    "red": "#c94a4a",
    "gray": "#6b828d",
    "blue": "#3b7dc8",
    "shadow": "rgba(33,50,59,.05)",
}
DARK = {
    "ink": "#e4edf0",
    "muted": "#93aab3",
    "card": "#182a32",
    "soft": "#1f343d",
    "track": "#2d444e",
    "line": "#2a404a",
    "green": "#4dbb82",
    "orange": "#e0943a",
    "red": "#e0716a",
    "gray": "#8fa6b0",
    "blue": "#5c9fe0",
    "shadow": "transparent",
}
# Each page's own soft tint, left to right: ((light, dark), (light, dark)).
TINTS = {
    "teal": (("#d9f0ec", "#15413f"), ("#e3ecfa", "#1c3148")),
    "violet": (("#e6e3fb", "#332e5a"), ("#dcf0ee", "#173d3e")),
    "blue": (("#dcebfb", "#1b3a58"), ("#e9e6fb", "#302c55")),
    "sand": (("#fcefd8", "#453519"), ("#fbe5e0", "#4a2c2a")),
    "green": (("#def3e4", "#1a4230"), ("#dcedf6", "#1b3848")),
}


def is_dark() -> bool:
    return st.context.theme.type == "dark"


def _either(light: str, dark: str) -> str:
    """The browser picks one, so a theme change shows at once, without a page update."""
    return f"light-dark({light},{dark})"


# Every colour above, ready for CSS and SVG.
EITHER = {name: _either(LIGHT[name], DARK[name]) for name in LIGHT}


def style(tint: str) -> None:
    """Card backgrounds and narrow windows. Colours themselves are in .streamlit/config.toml."""
    c = EITHER
    hero = f"linear-gradient(100deg, {', '.join(_either(*stop) for stop in TINTS[tint])})"
    shadow = f"0 1px 2px {c['shadow']}, 0 6px 18px {c['shadow']}"
    st.html(f"""<style>
.st-key-hero {{background: {hero}; border-radius: 1.2rem; padding: 1.3rem 1.5rem}}
[class*="st-key-card-"] {{background: {c["card"]}; box-shadow: {shadow}}}
[class*="st-key-tile-"] {{background: {c["soft"]}; border-radius: .8rem; padding: .8rem 1rem}}
[data-testid="stMarkdownContainer"] table {{display: block; max-width: 100%; overflow-x: auto}}
[data-testid="stCaptionContainer"], [data-testid="stCaptionContainer"] p {{color: {c["muted"]}; opacity: 1}}
[data-testid="stExpander"] details {{background: {c["card"]}}}
[data-testid="stColumn"]:has([class*="st-key-card-"]) {{min-width: min(20rem, 100%)}}
</style>""")


def card(key: str, **options: object) -> object:
    """A white panel. `key` must be unique on the page."""
    return st.container(border=True, key=f"card-{key}", **options)


# Drawings ---------------------------------------------------------------------


def ring(score: float, colour: str, size: int = 96) -> str:
    """The score as a ring that fills up to 10."""
    c = EITHER
    length = 2 * math.pi * 42
    filled = length * min(max(score / 10, 0), 1)
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" style="color-scheme: light dark" width="{size}" height="{size}" '
        'viewBox="0 0 100 100" font-family="Source Sans Pro, Segoe UI, sans-serif">'
        f'<circle cx="50" cy="50" r="42" fill="none" stroke="{c["track"]}" stroke-width="10"/>'
        f'<circle cx="50" cy="50" r="42" fill="none" stroke="{c[colour]}" stroke-width="10" '
        f'stroke-linecap="round" stroke-dasharray="{filled:.1f} {length:.1f}" '
        'transform="rotate(-90 50 50)"/>'
        f'<text x="50" y="55" text-anchor="middle" font-size="30" font-weight="700" '
        f'fill="{c["ink"]}">{score:.1f}</text>'
        f'<text x="50" y="72" text-anchor="middle" font-size="13" fill="{c["muted"]}">of 10</text>'
        "</svg>"
    )


def show_ring(score: float, colour: str, label: str, size: int = 96) -> None:
    st.image(ring(score, colour, size), width=size, alt=f"Score {score:.1f} of 10, {label}")


@dataclass(frozen=True)
class Gauge:
    """A strip with zones and a marker, so a number can be judged at a glance."""

    value: float
    low: float
    high: float
    cuts: tuple[float, ...]  # where one zone ends and the next begins
    zones: tuple[str, ...]  # a colour for each zone: one more than the cuts
    ends: tuple[str, str]  # words under the left and right end


def gauge(g: Gauge) -> str:
    c, width = EITHER, 300

    def at(value: float) -> float:
        share = (min(max(value, g.low), g.high) - g.low) / (g.high - g.low)
        return 8 + share * (width - 16)

    edges = [g.low, *g.cuts, g.high]
    parts = []
    for start, end, zone in zip(edges[:-1], edges[1:], g.zones, strict=True):
        x, wide = at(start) + 1, at(end) - at(start) - 2
        parts.append(
            f'<rect x="{x:.1f}" y="9" width="{wide:.1f}" height="8" rx="4" '
            f'fill="{c[zone]}" opacity=".45"/>'
        )
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" style="color-scheme: light dark" viewBox="0 0 {width} 40" '
        f'font-family="Source Sans Pro, Segoe UI, sans-serif" font-size="12" fill="{c["muted"]}">'
        + "".join(parts)
        + f'<circle cx="{at(g.value):.1f}" cy="13" r="7" fill="{c["ink"]}" stroke="{c["soft"]}" '
        f'stroke-width="2"/><text x="8" y="36">{escape(g.ends[0])}</text>'
        f'<text x="{width - 8}" y="36" text-anchor="end">{escape(g.ends[1])}</text></svg>'
    )


# Tiles ------------------------------------------------------------------------


@dataclass(frozen=True)
class Tile:
    """One reading: what it is, its value, a short verdict and what that means."""

    name: str
    value: str
    verdict: str = ""
    colour: str = "gray"
    meaning: str = ""
    term: str | None = None  # an entry in the dictionary, shown when hovering the (?)
    help: str | None = None  # used when there is no entry
    gauge: Gauge | None = None


def show_tiles(key: str, tiles: Iterable[Tile], columns: int = 3) -> None:
    grid = st.grid(columns, min_column_width=230, gap="small")
    for i, t in enumerate(tiles):
        with grid.container(key=f"tile-{key}-{i}", height="stretch", gap="xsmall"):
            badge = f" :{t.colour}-badge[{t.verdict}]" if t.verdict else ""
            st.markdown(f"**{t.name}**", help=GLOSSARY[t.term] if t.term else t.help)
            st.markdown(f"#### {t.value}{badge}")
            if t.gauge:
                st.image(gauge(t.gauge), width="stretch", alt=f"{t.name}: {t.verdict or t.value}")
            if t.meaning:
                st.caption(t.meaning)
