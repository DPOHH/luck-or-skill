"""The dashboard pages, run by Streamlit's own test tool with fake vendors."""

import tomllib
from datetime import date, timedelta

import numpy as np
import pandas as pd
import pytest
from conftest import ROOT, FakeVendor, Time, make_bars
from streamlit.testing.v1 import AppTest
from test_economy import FakeAgencies, data, dates
from test_options import CLOSE
from test_pipeline import PANELS, healthy, rising

from luck_or_skill.data.base import NoData
from luck_or_skill.data.market import MarketData
from luck_or_skill.economy.store import EconomyData
from luck_or_skill.game import AHEAD, ROUNDS, SCORE, YOU, tally
from luck_or_skill.models import Match, NewsFeed, NewsItem
from luck_or_skill.pipeline import Analyst
from luck_or_skill.render.markdown import BANNER
from luck_or_skill.report_card.backfill import BackfillStore
from luck_or_skill.report_card.card import LIVE, PARTIAL, ReportCard, build
from luck_or_skill.report_card.results import HORIZONS
from luck_or_skill.storage.watchlist import Watchlist
from luck_or_skill.ui import charts, common, report_card, words
from luck_or_skill.ui.course import LESSONS, PARTS, lucky, payoff
from luck_or_skill.ui.ticker import TABS

NOW = CLOSE + timedelta(hours=10)
PLAIN_TITLES = {title.split(". ", 1)[1] for title in PANELS}


def news():
    stamp = {"symbol": "X", "source": "yfinance", "as_of": CLOSE, "fetched_at": CLOSE}
    texts = ["$5 to ~$6~ :red[NVDA] <script>x</script>", "NVDA rises", "NVDA sells more chips"]
    items = [
        NewsItem(
            id=str(i),
            headline=text,
            publisher="Wire",
            url="https://example.com/a",
            published=CLOSE,
            summary="",
        )
        for i, text in enumerate(texts)
    ]
    return NewsFeed(**stamp, delayed=False, items=items, lookback_days=7)


class Figures(FakeAgencies):
    """The agencies, with one figure and one announcement."""

    def announcements(self):
        feed = news()
        item = feed.items[1].model_copy(
            update={"headline": "Fed statement", "url": "https://www.federalreserve.gov/x"}
        )
        return feed.model_copy(update={"symbol": "announcements", "items": [item]})

    def calendar(self):
        return dates(("Economic growth (GDP)", "bea", NOW + timedelta(days=5)), at=NOW)

    def bea(self, _):
        return data("bea", NOW, gdp=[(date(2026, 4, 1), 2.2), (date(2026, 7, 1), 4.3)])


@pytest.fixture
def use(settings, database, monkeypatch):
    """Point the dashboard at fake vendors."""

    def run(**answers):
        time = Time(NOW)
        vendors = {
            "yfinance": FakeVendor("yfinance", time, **answers),
            "finnhub": FakeVendor("finnhub", time),
        }
        market = MarketData(settings, database, vendors, now=time)
        analyst = Analyst(
            settings, market, database, now=time, sentiment=lambda texts: [0.5] * len(texts)
        )
        common.forget()
        store = EconomyData(settings, database, Figures(time), time)
        monkeypatch.setattr(common, "_economy", lambda: store)
        monkeypatch.setattr(common, "_analyst", lambda: analyst)
        monkeypatch.setattr(common, "settings", lambda: settings)
        monkeypatch.setattr(common, "_database", lambda: database)
        monkeypatch.setattr(common, "market", lambda: market)
        monkeypatch.setattr(common, "backfill_later", lambda: None)
        for name in ("watchlist", "ticker"):
            monkeypatch.setattr(f"luck_or_skill.ui.{name}.backfill_later", lambda: None)
        monkeypatch.setattr("luck_or_skill.ui.watchlist.market", lambda: market)
        for name in ("watchlist", "ticker", "news", "economy", "guide", "whatif"):
            monkeypatch.setattr(f"luck_or_skill.ui.{name}.settings", lambda: settings)
        return analyst

    yield run
    common.forget()


def watchlist_app():
    from luck_or_skill.ui import watchlist

    watchlist.page()


def ticker_app():
    from luck_or_skill.ui import ticker

    ticker.page()


def news_app():
    from luck_or_skill.ui import news

    news.page()


def economy_app():
    from luck_or_skill.ui import economy

    economy.page()


def beginner_app():
    from luck_or_skill.ui import beginner

    beginner.page()


def whatif_app():
    from luck_or_skill.ui import whatif

    whatif.page()


def report_card_app():
    from luck_or_skill.ui import report_card

    report_card.page()


def open_page(page, **params):
    app = AppTest.from_function(page, default_timeout=60)
    for key, value in params.items():
        app.query_params[key] = value
    app.run()
    assert not app.exception, app.exception
    return app


def words_on(app):
    return "\n".join(x.value for kind in ("markdown", "caption") for x in app.get(kind))


def test_watchlist_is_ranked_and_marks_what_is_missing(use, settings):
    use(**healthy())
    app = open_page(watchlist_app)
    table = app.dataframe[0].value
    assert sorted(table["Ticker"]) == sorted(settings.config.watchlist)
    assert list(table["Score"]) == sorted(table["Score"], reverse=True)
    assert "Options" in table.set_index("Ticker").loc["D05.SI", "Missing"]
    assert table["Change"].isna().all()
    assert BANNER in words_on(app)
    assert "DELAYED" in words_on(app)


def test_watchlist_change_is_against_the_day_before(use, database):
    analyst = use(**healthy(history=make_bars(rising(599), end=CLOSE - timedelta(days=1))))
    before = analyst.analyse("NVDA").overall.score
    use(**healthy())
    # The cached history would hide the new bar, so drop it.
    with database.connect() as db:
        db.execute("DELETE FROM cache")
    table = open_page(watchlist_app).dataframe[0].value.set_index("Ticker")
    row = table.loc["NVDA"]
    assert row["Change"] == pytest.approx(row["Score"] - before, abs=0.06)


def test_one_broken_ticker_does_not_hide_the_others(use, monkeypatch, settings):
    analyst = use(**healthy())
    real = analyst.analyse

    def sometimes(symbol):
        if symbol == "TSLA":
            raise RuntimeError("secret detail")
        return real(symbol)

    monkeypatch.setattr(analyst, "analyse", sometimes)
    app = open_page(watchlist_app)
    assert len(app.dataframe[0].value) == len(settings.config.watchlist) - 1
    assert "TSLA" in app.error[0].value
    assert "secret detail" not in app.error[0].value


@pytest.mark.parametrize("symbol", ["NVDA", "AAPL", "TSLA", "SPY", "D05.SI"])
def test_every_ticker_shows_eight_panels(use, symbol):
    use(**healthy(news=news()))
    app = open_page(ticker_app, symbol=symbol)
    assert PLAIN_TITLES <= {s.value for s in app.subheader}
    assert BANNER in words_on(app)
    assert "DELAYED" in words_on(app)


def test_ticker_page_with_no_data_at_all(use):
    use()
    app = open_page(ticker_app, symbol="NVDA")
    assert PLAIN_TITLES <= {s.value for s in app.subheader}
    assert app.warning[0].value.count("\n- ") == 4
    assert "isn't enough data" in words_on(app)
    assert "MISSING" in words_on(app)


def test_ticker_page_without_options(use):
    use(**healthy(options=NoData("no options chain for X")))
    app = open_page(ticker_app, symbol="NVDA")
    assert any("no options chain" in w.value for w in app.warning)


def test_every_panel_has_a_tab_an_explanation_and_a_glossary(settings):
    numbers = sorted(n for held in TABS.values() for n in held)
    assert numbers == list(range(1, 12)) == sorted(words.PANEL_HELP) == sorted(words.PANEL_WORDS)
    for terms in words.PANEL_WORDS.values():
        assert words.glossary(terms)


def test_plain_summary_follows_the_scores(use):
    use(**healthy(news=news()))
    text = words_on(open_page(ticker_app, symbol="NVDA"))
    assert "The price trend points up, and " in text
    assert "recent news is mostly positive" in text


def test_news_page_is_newest_first_with_official_announcements(use):
    feed = news()
    for hours, item in enumerate(feed.items):
        item.published = CLOSE - timedelta(hours=hours)
        item.url = f"https://example.com/{hours}"
    use(**healthy(news=feed))
    app = open_page(news_app)
    text = words_on(app)
    assert text.index("NVDA rises") < text.index("NVDA sells more chips")
    assert text.count("NVDA rises") == 1  # one story, though every ticker has it
    assert "Fed statement" in text
    assert "<script" not in text
    app.segmented_control[0].select("Official").run()
    assert not app.exception
    assert "NVDA rises" not in words_on(app)


def test_news_page_says_when_a_ticker_has_no_news(use):
    use(**healthy())
    assert "D05.SI" in open_page(news_app).info[0].value


def test_economy_page_shows_figures_and_gaps(use):
    use()
    app = open_page(economy_app)
    assert app.metric[1].value == "4.3%"
    assert app.metric[0].value == "–"
    assert "Inflation (CPI)" in app.warning[0].value
    assert "Economic growth (GDP)" in words_on(app)
    assert BANNER in words_on(app)


def test_guide_explains_every_word(use):
    use()
    text = words_on(open_page(beginner_app))
    assert all(f"**{term}:**" in text for term in words.GLOSSARY)
    assert "What the score means" in text or "Strong setup" in text


def test_pages_update_themselves(use):
    use(**healthy())
    app = open_page(watchlist_app)
    assert "updates every 5 minutes" in words_on(app)


@pytest.mark.parametrize("bad", ["../../x", "<script>", "", "A B"])
def test_a_bad_symbol_in_the_address_is_refused(use, bad):
    analyst = use(**healthy())
    app = open_page(ticker_app, symbol=bad)
    assert app.error
    assert not app.subheader
    assert not analyst._market._providers["yfinance"].calls


def test_headlines_cannot_add_formatting(use):
    use(**healthy(news=news()))
    text = words_on(open_page(ticker_app, symbol="NVDA"))
    assert "<script" not in text
    assert ":red[" not in text
    assert "\\$5 to \\~\\$6\\~" in text


def test_only_us_tickers_use_tradingview(use):
    use(**healthy())
    us, sgx = (open_page(ticker_app, symbol=s) for s in ("NVDA", "D05.SI"))
    assert "Chart: TradingView" in words_on(us)
    assert "Chart: TradingView" not in words_on(sgx)
    assert "Daily close, 1 year" in [s.value for s in sgx.subheader]


def test_tradingview_attribution_is_intact():
    from luck_or_skill.ui.charts import tradingview

    html = tradingview("BRK-B", "Asia/Singapore", True, 500)
    assert 'class="tradingview-widget-copyright"' in html
    assert 'href="https://www.tradingview.com/"' in html
    assert '"symbol": "BRK.B"' in html


def test_dashboard_listens_on_this_computer_only():
    config = tomllib.loads((ROOT / ".streamlit/config.toml").read_text("utf-8"))
    assert config["server"]["address"] == "localhost"
    assert config["browser"]["gatherUsageStats"] is False


@pytest.fixture
def use_card(settings, database, monkeypatch):
    def run(days):
        bars = make_bars(rising(300), end=CLOSE)
        rows = [(d.date(), 9.0, 9.0) for d in bars.df().index[-days:]] if days else []
        for symbol in ("NVDA", "SPY"):
            BackfillStore(database).save(symbol, rows)
        time = Time(NOW)
        market = MarketData(
            settings, database, {"yfinance": FakeVendor("yfinance", time, history=bars)}, now=time
        )
        card = build(settings, database, market)
        monkeypatch.setattr("luck_or_skill.ui.report_card.load_report_card", lambda: card)
        monkeypatch.setattr("luck_or_skill.ui.report_card.settings", lambda: settings)
        monkeypatch.setattr(common, "_database", lambda: database)

    return run


def test_report_card_labels_the_partial_backfill(use_card):
    use_card(200)
    app = open_page(report_card_app)
    text = words_on(app)
    assert BANNER in text
    assert "PARTIAL BACKFILL" in text
    assert "| 5 | Strong setup | 195 |" in text
    assert "DELAYED" in text
    app.selectbox[2].select("SPY").run()
    assert not app.exception
    assert "Average return" in [s.value for s in app.subheader]


def test_report_card_live_view_never_shows_backfill(use_card):
    use_card(200)
    app = open_page(report_card_app)
    app.selectbox[0].select("Live scores").run()
    assert not app.exception
    assert "PARTIAL BACKFILL" not in words_on(app)
    assert "No saved scores" in app.info[0].value


@pytest.mark.parametrize("days", [0, 20])
def test_report_card_without_enough_data(use_card, days):
    use_card(days)
    app = open_page(report_card_app)
    assert app.info
    assert "Strong setup | 15 |" in words_on(app) or not days


def button(app, label):
    return next(b for b in app.button if b.label == label)


def test_searching_and_adding_a_stock(use, database, settings, monkeypatch):
    use(**healthy())
    found = [Match(symbol="KO", name="Coca-Cola $x$", kind="Share", exchange="NYSE")]
    market = common.market()
    monkeypatch.setattr(market, "search", lambda _: found, raising=False)
    app = open_page(watchlist_app)
    app.text_input(key="search").set_value("coca cola").run()
    assert "**KO** · Coca-Cola \\$x\\$" in words_on(app)
    app.button(key="add-KO").click().run()
    assert not app.exception
    saved = Watchlist(database, settings.config.watchlist)
    assert saved.symbols()[-1] == "KO"
    assert "KO" in list(app.dataframe[0].value["Ticker"])
    app.selectbox(key="to_remove").select("KO").run()
    button(app, "Remove it").click().run()
    assert "KO" not in saved.symbols()


def test_a_ticker_without_prices_is_not_added(use, database, settings, monkeypatch):
    use()
    found = [Match(symbol="KO", name="Coca-Cola", kind="Share", exchange="NYSE")]
    monkeypatch.setattr(common.market(), "search", lambda _: found, raising=False)
    app = open_page(watchlist_app)
    app.text_input(key="search").set_value("coca").run()
    app.button(key="add-KO").click().run()
    assert "KO" not in Watchlist(database, settings.config.watchlist).symbols()


def test_every_lesson_opens_and_its_right_answer_counts(use):
    use(**healthy())
    app = open_page(beginner_app)
    for i, lesson in enumerate(LESSONS):
        app.button(key=f"lesson-{i}").click().run()
        assert not app.exception, lesson.title
        assert lesson.title in [h.value for h in app.header]
        wrong = (lesson.answer + 1) % len(lesson.options)
        app.radio(key=f"quiz-{i}").set_value(wrong).run()
        assert i not in app.session_state["lessons_done"]
        app.radio(key=f"quiz-{i}").set_value(lesson.answer).run()
        assert i in app.session_state["lessons_done"]
    assert any("finished the course" in s.value for s in app.success)


def test_the_course_parts_cover_every_lesson():
    assert sum(count for _, count in PARTS) == len(LESSONS)


def test_learn_page_opens_without_fetching_anything(use):
    analyst = use(**healthy())
    assert not open_page(beginner_app).exception
    assert not any(p.calls for p in analyst._market._providers.values())


def test_paying_off_a_card():
    assert payoff(100, 12, 101) == (1, pytest.approx(1))  # 12% a year is 1% a month
    assert payoff(1000, 27.8, 20) is None  # what the lesson's question says
    assert payoff(1000, 27.8, 100)[0] == 12


def test_lucky_guesses_match_what_the_lesson_says():
    assert sum(lucky(1000, k) for k in range(11)) == pytest.approx(1000)
    assert sum(lucky(1000, k) for k in (8, 9, 10)) == pytest.approx(55, abs=0.5)


def test_what_if_page_answers_and_goes_back_to_today(use):
    use(**healthy(history=make_bars(rising(9000), end=CLOSE)))
    app = open_page(whatif_app)
    # The fake agencies only publish growth, so the first example changes nothing.
    assert "today's value" in app.info[0].value
    assert [n.key for n in app.number_input] == ["whatif_gdp"]
    app.number_input(key="whatif_gdp").set_value(1.0).run()
    assert not app.exception
    text = words_on(app)
    assert "economic growth fell from **4.3%** to **1.0%**" in text
    for name in ("Bear case", "Middle", "Bull case", "Savers"):
        assert name in text
    assert "not a forecast" in text
    button(app, "Back to today").click().run()
    assert "today's value" in app.info[0].value


def test_what_if_page_without_figures(use):
    use()
    common.load_economy().figures.clear()
    assert "can't be loaded" in open_page(whatif_app).warning[0].value


def test_watchlist_shows_where_the_signs_point(use, settings):
    use(**healthy())
    text = words_on(open_page(watchlist_app))
    table = next(m for m in text.split("\n") if m.startswith("| Stock | Up / down | Trend"))
    assert table.endswith("| Rating | Check |")
    for symbol in settings.config.watchlist:
        assert f"| **{symbol}** | " in text
    assert "haven't been tested as a forecast" in text


# Beat the score and the Report card's verdict ----------------------------------------


@pytest.fixture
def past(settings, monkeypatch):
    """Ten years of made-up past scores for two stocks, on both pages."""
    n = 2600
    rng = np.random.default_rng(1)
    bars, parts = {}, []
    for symbol in ("AAA", "BBB", "SPY"):
        prices = list(100 * np.exp(np.cumsum(rng.normal(0.0004, 0.015, n))))
        bars[symbol] = make_bars(prices, end=CLOSE, symbol=symbol, name=f"Company {symbol}")
        frame = bars[symbol].df(completed_only=True)
        part = pd.DataFrame(
            {
                "symbol": symbol,
                "session": frame.index.date,
                "position": range(len(frame)),
                "partial": rng.uniform(1, 10, len(frame)),
            }
        )
        for days in HORIZONS:
            part[f"return_{days}"] = part[f"vs_{days}"] = rng.normal(1, 5, len(frame))
        part["technical"] = part["volume_pressure"] = part["partial"]
        parts.append(part)
    samples = {LIVE: pd.DataFrame(), PARTIAL: pd.concat(parts, ignore_index=True)}
    card = ReportCard(samples, 0, bars, [], settings)
    for name in ("game", "report_card"):
        monkeypatch.setattr(f"luck_or_skill.ui.{name}.load_report_card", lambda: card)
    monkeypatch.setattr("luck_or_skill.ui.report_card.settings", lambda: settings)
    monkeypatch.setattr(common, "settings", lambda: settings)
    return card


def game_app():
    from luck_or_skill.ui import game

    game.page()


def test_a_whole_game_can_be_played(past):
    app = open_page(game_app)
    for i in range(ROUNDS):
        rounds = app.session_state["game_rounds"]
        assert "Company" not in words_on(app)  # nothing gives the stock away before the answer
        app.button(key="game_up" if i % 2 else "game_down").click().run()
        assert not app.exception
        assert f"This was {rounds[i].name}" in words_on(app)
        app.button(key="game_next").click().run()
        assert not app.exception
        assert app.session_state["game_rounds"] == rounds
    right = tally(rounds, [bool(i % 2) for i in range(ROUNDS)])
    assert f"{right[YOU]} to {right[SCORE]}" in app.subheader[0].value
    assert "past days" in app.subheader[1].value
    app.button(key="game_again").click().run()
    assert app.session_state["game_answers"] == []
    assert app.session_state["game_rounds"] != rounds


def test_names_can_stay_hidden(past):
    app = open_page(game_app)
    app.toggle(key="game_hide").set_value(True).run()
    for _ in range(2):
        app.button(key="game_up").click().run()
        assert "Company" not in words_on(app)
        assert "stays hidden" in words_on(app)
        app.button(key="game_next").click().run()


def test_the_hidden_days_are_not_sent_before_the_answer(past):
    app = open_page(game_app)
    first = app.session_state["game_rounds"][0]
    hidden = charts.game_chart(first, False, False).to_dict()
    days = [row["Day"] for rows in hidden["datasets"].values() for row in rows if "Change" in row]
    assert max(days) == 0
    shown = charts.game_chart(first, True, False).to_dict()
    assert any(row.get("Day") == AHEAD for rows in shown["datasets"].values() for row in rows)


def test_game_says_when_there_is_too_little_history(use_card, monkeypatch, settings):
    use_card(100)
    monkeypatch.setattr(common, "settings", lambda: settings)
    monkeypatch.setattr(
        "luck_or_skill.ui.game.load_report_card", lambda: report_card.load_report_card()
    )
    app = open_page(game_app)
    assert "aren't enough past scores" in app.info[0].value


def test_report_card_opens_with_the_verdict(past):
    app = open_page(report_card_app)
    assert app.subheader[0].value == "The score hasn't been shown to work"
    text = words_on(app)
    assert "Zero is inside that range" in text
    assert "Years high scores won" in text
    assert app.selectbox[0].value == PARTIAL
