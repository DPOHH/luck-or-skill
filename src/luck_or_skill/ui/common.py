"""Shared by the dashboard pages: loading, caching, the page header and safe text."""

from __future__ import annotations

import subprocess
import sys
import threading
from datetime import datetime

import pandas as pd
import streamlit as st

from luck_or_skill.config import Settings, load_settings
from luck_or_skill.data.cache import Database
from luck_or_skill.data.market import MarketData
from luck_or_skill.economy.figures import Economy
from luck_or_skill.economy.store import EconomyData
from luck_or_skill.models import Bars, Missing, NewsFeed
from luck_or_skill.pipeline import Analysis, Analyst
from luck_or_skill.render.markdown import BANNER
from luck_or_skill.report_card.card import ReportCard, build
from luck_or_skill.storage.watchlist import Watchlist
from luck_or_skill.ui.parts import style

KEEP_SECONDS = 300
_one_at_a_time = threading.Lock()  # two browser tabs shouldn't fetch the same data twice


@st.cache_resource
def settings() -> Settings:
    return load_settings()


@st.cache_resource
def _database() -> Database:
    return Database(settings().database)


@st.cache_resource
def _analyst() -> Analyst:
    return Analyst(settings())


@st.cache_resource
def _economy() -> EconomyData:
    return EconomyData(settings())


@st.cache_resource
def market() -> MarketData:
    return MarketData(settings(), _database())


def watchlist() -> Watchlist:
    return Watchlist(_database(), settings().config.watchlist)


@st.cache_data(ttl=KEEP_SECONDS, show_spinner=False)
def analyse(symbol: str) -> Analysis:
    with _one_at_a_time:
        return _analyst().analyse(symbol)


@st.cache_resource(ttl=KEEP_SECONDS, show_spinner=False)
def load_economy() -> Economy:
    with _one_at_a_time:
        return _economy().economy()


@st.cache_data(ttl=KEEP_SECONDS, show_spinner=False)
def load_announcements() -> NewsFeed | Missing:
    with _one_at_a_time:
        return _economy().announcements()


@st.cache_resource(ttl=KEEP_SECONDS, show_spinner=False)
def load_report_card() -> ReportCard:
    with _one_at_a_time:
        return build(settings(), _database(), market())


@st.cache_data(ttl=12 * 3600, show_spinner=False)
def load_prices(symbol: str) -> pd.DataFrame | Missing:
    """Finished daily bars, for charts that aren't about one of the analysed tickers."""
    with _one_at_a_time:
        bars = market().history(symbol)
    return bars.df(completed_only=True) if isinstance(bars, Bars) else bars


def forget() -> None:
    """Drop what this page remembers. The saved copies on disk still respect every limit."""
    for loader in (analyse, load_economy, load_announcements, load_report_card, load_prices):
        loader.clear()


class _Backfiller:
    """Scores the past days of newly added tickers in a separate program, one run at a time."""

    def __init__(self) -> None:
        self._lock, self._wanted, self._running = threading.Lock(), False, False

    def start(self) -> None:
        with self._lock:
            self._wanted = True
            if self._running:
                return  # the current run goes round again
            self._running = True
        threading.Thread(target=self._work, daemon=True).start()

    def _work(self) -> None:
        while True:
            with self._lock:
                if not self._wanted:
                    self._running = False
                    return
                self._wanted = False
            quiet = subprocess.DEVNULL
            flags = 0
            if sys.platform == "win32":
                flags = subprocess.CREATE_NO_WINDOW | subprocess.BELOW_NORMAL_PRIORITY_CLASS
            subprocess.run(
                [sys.executable, "-c", "from luck_or_skill.cli import main; main()", "backfill"],
                cwd=load_settings().root,
                stdin=quiet,
                stdout=quiet,
                stderr=quiet,
                creationflags=flags,
                check=False,
            )


@st.cache_resource
def _backfiller() -> _Backfiller:
    return _Backfiller()


def backfill_later() -> None:
    _backfiller().start()


def header(title: str, about: str, icon: str, tint: str = "teal") -> None:
    style(tint)
    with st.container(key="hero", gap="small"):
        top = st.container(horizontal=True, vertical_alignment="center")
        top.title(title, icon=f":material/{icon}:", width="stretch")
        if top.button("Refresh", icon=":material/refresh:", help="Look for newer data now"):
            forget()
            st.rerun()
        st.markdown(about)
        st.caption(
            f"{BANNER} · Page loaded {datetime.now(settings().zone):%H:%M}, "
            f"updates every {KEEP_SECONDS // 60} minutes while open"
        )
    st.session_state["page_just_ran"] = True
    _keep_fresh()


@st.fragment(run_every=KEEP_SECONDS + 5)  # just after the remembered copies run out
def _keep_fresh() -> None:
    """Runs once with the page, then on its own timer, when it reloads the page."""
    if not st.session_state.pop("page_just_ran", False):
        st.rerun()


def load_watchlist() -> list[Analysis]:
    """Every ticker that could be analysed, with a message for each that couldn't."""
    symbols = watchlist().symbols()
    rows, failed = [], []
    bar = st.progress(0.0, "Loading…")
    for i, symbol in enumerate(symbols):
        bar.progress(
            i / len(symbols), f"Loading {symbol}. The first load of the day takes longest."
        )
        try:
            rows.append(analyse(symbol))
        except Exception as error:  # noqa: BLE001 - one bad ticker mustn't hide the others
            failed.append(f"{symbol} couldn't be analysed ({type(error).__name__}).")
    bar.empty()
    for message in failed:
        st.error(message)
    return rows


def safe(text: str) -> str:
    """Report text for st.markdown, which would read $ as maths and ~ as strikethrough."""
    text = text.replace("$", "\\$").replace("~", "\\~")
    for flag, colour in (("DELAYED", "orange"), ("STALE", "red")):
        text = text.replace(f"**[{flag}]**", f":{colour}-badge[{flag}]")
    return text.replace("**MISSING**", ":gray-badge[MISSING]")
