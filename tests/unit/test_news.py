"""News rules from SCORING.md section 5, with a stand-in for the sentiment model."""

from datetime import UTC, datetime, timedelta

import httpx
import pytest

from luck_or_skill.config import NewsConfig
from luck_or_skill.data.base import NotConfigured, ProviderError
from luck_or_skill.data.providers.alphavantage import AlphaVantageProvider
from luck_or_skill.models import NewsFeed, NewsItem
from luck_or_skill.news.score import (
    merge_duplicates,
    names_for,
    news_factor,
    plain,
    rate_articles,
    relevance_of,
    whats_happening,
)
from luck_or_skill.news.sentiment import FinBert, SentimentUnavailable
from luck_or_skill.news.tags import event_tag
from luck_or_skill.scoring.overall import cases

NOW = datetime(2026, 12, 18, 12, tzinfo=UTC)
CONFIG = NewsConfig()


def item(headline, days_old=0.0, **changes):
    fields = {
        "id": headline,
        "headline": headline,
        "publisher": "Reuters",
        "url": "https://example.com/a",
        "published": NOW - timedelta(days=days_old),
    }
    return NewsItem(**(fields | changes))


def feed(*items):
    stamp = {"symbol": "NVDA", "source": "fake", "as_of": NOW, "fetched_at": NOW}
    return NewsFeed(**stamp, delayed=False, lookback_days=7, items=list(items))


def rate(*items, scores=None):
    """`scores` maps a word in the headline to its sentiment."""

    def model(headlines):
        return [next((v for k, v in (scores or {}).items() if k in h), 0.0) for h in headlines]

    return rate_articles(feed(*items), ["Nvidia", "NVDA"], model, NOW, CONFIG)


# Score ----------------------------------------------------------------------------


def test_score_by_hand():
    # Weights: 1 × 1 × 1 = 1, and 0.3 × 0.5 (3 days old) × 1.5 (earnings) = 0.225, and 0.3.
    # Average = (0.4 - 0.2 × 0.225 + 0) / 1.525 = 0.2328, then ÷ 0.5 = 0.4656, so 7.33.
    articles = rate(
        item("Nvidia alpha"),
        item("Rival earnings bravo", days_old=3),
        item("Charlie drifts sideways"),
        scores={"alpha": 0.4, "bravo": -0.2},
    )
    assert [a.weight for a in articles] == pytest.approx([1, 0.225, 0.3])
    assert news_factor(articles, CONFIG, 5).score == pytest.approx(7.33, abs=0.005)


def test_one_headline_cannot_decide_the_score():
    articles = rate(item("Nvidia alpha"), scores={"alpha": 1.0})
    # x = 1 ÷ 0.5 = 2, times 1/3 for a single article = 0.667.
    assert news_factor(articles, CONFIG, 5).score == pytest.approx(8.33, abs=0.005)


def test_score_stays_within_1_and_10():
    items = [item(f"Nvidia {w}") for w in ("alpha one", "beta two", "gamma three")]
    for value, score in ((1.0, 10), (-1.0, 1)):
        articles = rate(*items, scores={"Nvidia": value})
        assert news_factor(articles, CONFIG, 5).score == score


def test_score_does_not_drift_as_time_passes():
    items = [item("Nvidia alpha"), item("Nvidia bravo", days_old=2), item("Nvidia charlie")]

    def score(now):
        def model(headlines):
            return [0.5 if "alpha" in h else -0.3 for h in headlines]

        articles = rate_articles(feed(*items), ["Nvidia"], model, now, CONFIG)
        return news_factor(articles, CONFIG, 5).score

    assert score(NOW) == pytest.approx(score(NOW + timedelta(hours=9)))


def test_no_articles_is_missing():
    factor = news_factor([], CONFIG, 5)
    assert factor.score == 5
    assert "no headlines" in factor.missing


def test_neutral_headlines_count_but_are_not_quoted():
    articles = rate(
        item("Nvidia alpha"), item("Nvidia bravo"), item("Nvidia xyz"), scores={"alpha": 0.9}
    )
    factor = news_factor(articles, CONFIG, 5)
    assert len(factor.drivers) == 1
    assert "alpha" in factor.drivers[0]
    from luck_or_skill.config import ScoringConfig

    bull, bear = cases([factor], ScoringConfig())
    assert (len(bull), bear) == (1, [])


def test_vendor_sentiment_is_used_before_the_local_model():
    articles = rate(item("Nvidia alpha", sentiment=-0.6), scores={"alpha": 0.9})
    assert articles[0].sentiment == -0.6


# Duplicates, relevance, tags --------------------------------------------------------


def test_copies_count_once_from_their_first_appearance():
    stories = merge_duplicates(
        [
            item("Nvidia shares jump 12% after Senate hearing", id="late"),
            item("Nvidia shares jump 12% after Senate hearing!", days_old=1, id="first"),
            item("Micron falls on weak forecast"),
        ]
    )
    assert {(i.id, n) for i, n in stories} == {("first", 2), ("Micron falls on weak forecast", 1)}


@pytest.mark.parametrize(
    ("headline", "summary", "expected"),
    [
        ("Nvidia shares jump", "", 1.0),
        ("Why NVDA fell", "", 1.0),
        ("Micron falls", "It sells memory to Nvidia.", 0.6),
        ("Micron falls", "", 0.3),
        ("Nvidiary is a different word", "", 0.3),
    ],
)
def test_relevance(headline, summary, expected):
    assert relevance_of(item(headline, summary=summary), ["Nvidia", "NVDA"]) == expected


@pytest.mark.parametrize(
    ("symbol", "company", "name"),
    [
        ("NVDA", "NVIDIA Corporation", "NVIDIA"),
        ("AAPL", "Apple Inc.", "Apple"),
        ("TSLA", "Tesla, Inc.", "Tesla"),
        ("D05.SI", "DBS Group Holdings Ltd", "DBS"),
        ("AMZN", "Amazon.com, Inc.", "Amazon"),
        ("KO", "The Coca-Cola Company", "Coca-Cola"),
    ],
)
def test_short_company_names(symbol, company, name):
    assert name in names_for(symbol, company, [])


def test_everyday_words_are_not_the_company():
    names = names_for("AAPL", "Apple Inc.", [])
    assert relevance_of(item("Grandma's apple pie wins"), names) == 0.3
    assert "KO" not in names_for("KO", "The Coca-Cola Company", [])


@pytest.mark.parametrize(
    ("headline", "tag"),
    [
        ("Dow Jones Futures: Techs Fall On Micron Earnings", "earnings"),
        ("Nvidia Q3 revenue tops estimates", "earnings"),
        ("Apple raises full-year outlook", "guidance"),
        ("DBS cut its Oracle price target to $180", "analyst move"),
        ("Tesla upgraded to overweight", "analyst move"),
        ("Broadcom to acquire VMware", "M&A"),
        ("Lutnick says CEO should not face charges", "lawsuit/regulatory"),
        ("SEC opens inquiry into chip maker", "lawsuit/regulatory"),
        ("US tightens export controls on chips", "lawsuit/regulatory"),
        ("Cerence unveils in-vehicle platform", "product"),
        ("SocGen Warns Fed Could Derail AI Stock Rally", "macro"),
        ("Investors are fed up with waiting", None),
        ("Shares drift sideways", None),
        # Heavier events win when two match.
        ("Firm beats on earnings and agrees merger", "M&A"),
    ],
)
def test_event_tags(headline, tag):
    assert event_tag(headline) == tag


def test_summary_is_three_lines_of_counts_and_a_real_headline():
    articles = rate(
        item("Nvidia earnings alpha"),
        item("Rival bravo"),
        scores={"alpha": 0.9, "bravo": -0.5},
    )
    lines = whats_happening(articles)
    assert len(lines) == 3
    assert "2 stories since 18 Dec, 1 naming it" in lines[0]
    assert "1 positive, 0 neutral, 1 negative" in lines[0]
    assert "earnings (1)" in lines[1]
    assert "Nvidia earnings alpha" in lines[2]


def test_headlines_cannot_break_the_report():
    assert plain("A | B [x](http://bad) <script>`*") == "A / B (x)(http://bad) script"


# FinBERT wrapper ---------------------------------------------------------------------


def test_scores_are_saved_so_the_model_runs_once_per_headline(database, tmp_path):
    seen = []

    def model(headlines):
        seen.append(list(headlines))
        return [0.1 * len(h) for h in headlines]

    first = FinBert(database, tmp_path, model)(["a", "bb", "a"])
    again = FinBert(database, tmp_path, model)(["bb", "ccc"])
    assert first == pytest.approx([0.1, 0.2, 0.1])
    assert again == pytest.approx([0.2, 0.3])
    assert seen == [["a", "bb"], ["ccc"]]


def test_missing_model_is_reported_not_guessed(database, tmp_path, monkeypatch):
    def broken(folder):
        raise SentimentUnavailable("FinBERT couldn't be downloaded (OSError)")

    monkeypatch.setattr("luck_or_skill.news.sentiment._load", broken)
    with pytest.raises(SentimentUnavailable):
        FinBert(database, tmp_path)(["a"])


# Alpha Vantage, off by default ----------------------------------------------------------


def alpha(reply, key="made-up-value"):
    transport = httpx.MockTransport(lambda request: reply)
    return AlphaVantageProvider(lambda f: f(), key, 7, transport, lambda: NOW)


def test_alphavantage_news():
    entry = {
        "title": "Nvidia jumps",
        "url": "https://example.com/n",
        "time_published": "20261218T072300",
        "summary": "s",
        "source": "Reuters",
        "ticker_sentiment": [{"ticker": "NVDA", "ticker_sentiment_score": "0.31"}],
    }
    reply = httpx.Response(200, json={"feed": [entry, entry | {"url": "javascript:x"}]})
    (got,) = alpha(reply).news("NVDA").items
    assert got.sentiment == 0.31
    assert got.published == datetime(2026, 12, 18, 7, 23, tzinfo=UTC)
    (other,) = alpha(reply).news("AAPL").items
    assert other.sentiment is None


def test_alphavantage_errors_never_show_the_key():
    reply = httpx.Response(200, json={"Information": "limit for key made-up-value reached"})
    with pytest.raises(ProviderError) as error:
        alpha(reply).news("NVDA")
    assert "made-up-value" not in str(error.value)
    with pytest.raises(NotConfigured):
        alpha(reply, key=None)
