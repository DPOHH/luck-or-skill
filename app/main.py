"""The dashboard. Start it with: luck-or-skill dashboard"""

from functools import partial
from pathlib import Path

import streamlit as st

from luck_or_skill.ui import beginner, economy, game, news, report_card, ticker, watchlist, whatif

st.set_page_config(page_icon=":material/query_stats:", layout="wide")
st.logo(str(Path(__file__).with_name("logo.svg")), size="large")


def page(body: object, title: str, icon: str, path: str, **options: object) -> object:
    return st.Page(body, title=title, icon=f":material/{icon}:", url_path=path, **options)


ticker_page = page(ticker.page, "Stock", "candlestick_chart", "ticker")
game_page = page(game.page, "Beat the score", "sports_esports", "game")
report_page = page(report_card.page, "Report card", "fact_check", "report-card")
whatif_page = page(whatif.page, "What if?", "science", "what-if")
beginner_page = page(
    partial(beginner.page, beginner.Links(ticker_page, whatif_page, game_page, report_page)),
    "Learn",
    "school",
    "learn",
    default=True,
)
links = watchlist.Links(ticker_page, beginner_page, whatif_page, game_page, report_page)
watchlist_page = page(partial(watchlist.page, links), "Watchlist", "query_stats", "watchlist")
st.navigation(
    [
        beginner_page,
        game_page,
        whatif_page,
        report_page,
        watchlist_page,
        ticker_page,
        page(news.page, "News", "newspaper", "news"),
        page(economy.page, "Economy", "public", "economy"),
    ],
    position="top",
).run()
