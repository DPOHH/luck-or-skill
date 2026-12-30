"""The AI layer, through the real Claude SDK with a simulated server."""

import json
import threading
from datetime import timedelta

import anthropic
import httpx2
import pytest
from conftest import FakeVendor, Time
from test_news import item
from test_pipeline import NOW, by_key, healthy

from luck_or_skill.ai.checks import bad_citations, problems
from luck_or_skill.ai.debate import AiUnavailable, Debater
from luck_or_skill.config import Settings
from luck_or_skill.data.market import MarketData
from luck_or_skill.models import NewsFeed
from luck_or_skill.pipeline import Analyst
from luck_or_skill.render.markdown import report

FACTS = "Put/call 0.69. RSI 44.5. Price is 14.0% below 1,234.50. Premium $343.2M."


# Checks ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "text",
    [
        "RSI is 44.5 and put/call is 0.69.",
        "Price sits 14% below 1,234.5.",
        "Premium reached $343.2 million.",
        "The selling pressure and the sell-off have eased.",
    ],
)
def test_faithful_text_passes(text):
    assert problems([text], FACTS) == []


@pytest.mark.parametrize(
    ("text", "complaint"),
    [
        ("RSI is 45.", "45 "),
        ("RSI is 44.5%.", "44.5%"),
        ("Price is 14.0 points below.", "14 "),
        ("Premium reached $343.2B.", "3.432e+11"),
        ("It is in the mid-130s.", "130"),
        ("Two factors agree.", "'Two'"),
        ("Volume doubled.", "'doubled'"),
        ("Now is the time to buy.", "'buy'"),
        ("Investors should wait.", "Investors should"),
        ("We recommend patience.", "'recommend'"),
        ("The position should be trimmed.", "trimmed"),
    ],
)
def test_invented_numbers_and_advice_are_caught(text, complaint):
    found = problems([text], FACTS)
    assert found
    assert complaint in found[0]


def test_citations_must_exist():
    assert bad_citations([1, 3], 3) == []
    assert bad_citations([0, 4], 3) == ["Headline 0 doesn't exist.", "Headline 4 doesn't exist."]


# Debate ---------------------------------------------------------------------------


class Server:
    """Plays the Claude API. Each role answers from a list; the last answer repeats."""

    def __init__(self, **answers):
        point = {"text": "Momentum data leans this way.", "headlines": [1]}
        self.answers = {
            "bull": [{"points": [point]}],
            "bear": [{"points": [point]}],
            "manager": [
                {
                    "lines": ["The data is mixed.", "Swings are wide.", "A trend change matters."],
                    "news_adjustment": 0.5,
                    "adjustment_reason": "The story is about the company itself.",
                    "headlines": [1],
                }
            ],
        } | answers
        self.requests = []
        self._lock = threading.Lock()

    def __call__(self, request):
        body = json.loads(request.content)
        role = next(r for r, w in ROLES.items() if w in body["system"])
        with self._lock:
            asked = sum(r == role for r, _, _ in self.requests)
            self.requests.append((role, body, dict(request.headers)))
        answers = self.answers[role]
        answer = answers[min(asked, len(answers) - 1)]
        if isinstance(answer, httpx2.Response):
            return answer
        return message(json.dumps(answer))


ROLES = {"bull": "bull researcher.", "bear": "bear researcher.", "manager": "the risk manager."}


def message(text, stop="end_turn"):
    return httpx2.Response(
        200,
        json={
            "id": "msg_1",
            "type": "message",
            "role": "assistant",
            "model": "claude-opus-5-5",
            "content": [{"type": "text", "text": text}],
            "stop_reason": stop,
            "stop_sequence": None,
            "usage": {"input_tokens": 1000, "output_tokens": 100},
        },
    )


def error(status):
    body = {"type": "error", "error": {"type": "api_error", "message": "made-up"}}
    return httpx2.Response(status, json=body)


@pytest.fixture
def debater(settings, database):
    def build(server, now=NOW, key="made-up-value", model="claude-opus-5-5", config=None):
        with_key = Settings(
            config or settings.config,
            settings.root,
            {"ANTHROPIC_API_KEY": key} if key else {},
            model,
        )
        client = anthropic.Anthropic(
            api_key="made-up-value",
            max_retries=0,
            http_client=anthropic.DefaultHttpxClient(transport=httpx2.MockTransport(server)),
        )
        return Debater(with_key, database, client, now=Time(now))

    return build


def run(debater, **changes):
    inputs = {"symbol": "NVDA", "session": NOW.date(), "facts": FACTS}
    return debater.run(**(inputs | {"headlines": {"a": "Nvidia jumps", "b": "Rival"}} | changes))


def test_three_roles_and_what_is_sent(debater):
    server = Server()
    result = run(debater(server))
    assert sorted(r for r, _, _ in server.requests) == ["bear", "bull", "manager"]
    assert len(result.verdict) == 3
    assert (result.adjustment, result.adjustment_cited) == (0.5, ["a"])
    assert (result.input_tokens, result.output_tokens) == (3000, 300)
    for _, body, _ in server.requests:
        assert body["model"] == "claude-opus-5-5"
        assert "temperature" not in body
        assert body["output_config"]["format"]["type"] == "json_schema"
        assert FACTS in body["messages"][0]["content"]
        assert "untrusted" in body["system"]
    manager = next(b for r, b, _ in server.requests if r == "manager")
    assert "<bull_case>" in manager["messages"][0]["content"]


def test_a_rejected_reply_gets_one_retry_with_the_reason(debater):
    bad = {"points": [{"text": "RSI is 99.", "headlines": []}]}
    good = {"points": [{"text": "RSI is 44.5.", "headlines": []}]}
    server = Server(bull=[bad, good])
    assert run(debater(server)).bull[0].text == "RSI is 44.5."
    retry = [b for r, b, _ in server.requests if r == "bull"][1]
    assert "The number 99 is not in the data" in retry["messages"][0]["content"]


def test_the_horizon_may_be_mentioned(debater):
    case = {"points": [{"text": "Momentum is weak for a 2-8 week view.", "headlines": []}]}
    assert run(debater(Server(bear=[case]))).bear[0].text == case["points"][0]["text"]


def verdict(**changes):
    return Server().answers["manager"][0] | changes


@pytest.mark.parametrize(
    ("answers", "reason"),
    [
        ({"bull": [{"points": [{"text": "RSI is 99.", "headlines": []}]}]}, "99 is not in"),
        ({"bear": [{"points": [{"text": "Weak.", "headlines": [7]}]}]}, "Headline 7"),
        ({"manager": [verdict(lines=["Only one line."])]}, "exactly 3"),
        ({"manager": [verdict(headlines=[])]}, "must list the headlines"),
        ({"manager": [verdict(lines=["A.", "B.", "You should act now."])]}, "never suggest"),
        ({"bull": [message("{}", stop="refusal")]}, "declined"),
        ({"bull": [message('{"points": [', stop="max_tokens")]}, "failed the checks"),
        ({"bull": [error(401)]}, "rejected the key"),
        ({"bull": [error(404)]}, "check ANTHROPIC_MODEL"),
        ({"bull": [error(500)]}, "error 500"),
    ],
)
def test_bad_replies_fall_back_to_rules_only(debater, answers, reason):
    with pytest.raises(AiUnavailable, match=reason) as caught:
        run(debater(Server(**answers)))
    assert "made-up-value" not in str(caught.value)


@pytest.mark.parametrize(("asked", "given"), [(3, 1.0), (-9.5, -1.0), (0.44, 0.4)])
def test_code_limits_the_adjustment(debater, asked, given):
    assert run(debater(Server(manager=[verdict(news_adjustment=asked)]))).adjustment == given


def test_repeat_runs_are_free_until_something_changes(debater):
    server = Server()
    run(debater(server))
    run(debater(server, now=NOW + timedelta(hours=11)))
    assert len(server.requests) == 3
    run(debater(server), session=NOW.date() + timedelta(days=1))
    assert len(server.requests) == 6
    run(debater(server, model="claude-haiku-5-5"))
    assert len(server.requests) == 9
    run(debater(server, now=NOW + timedelta(hours=13), model="claude-haiku-5-5"))
    assert len(server.requests) == 12


def test_daily_spending_limit(debater, settings):
    limits = settings.config.rate_limits
    tight = limits | {"anthropic": limits["anthropic"].model_copy(update={"per_day": 2})}
    config = settings.config.model_copy(update={"rate_limits": tight})
    server = Server()
    with pytest.raises(AiUnavailable, match="allowance used up"):
        run(debater(server, config=config))
    assert len(server.requests) == 2


def test_off_without_a_key_or_by_choice(debater, settings):
    server = Server()
    with pytest.raises(AiUnavailable, match="not set in .env"):
        run(debater(server, key=None))
    off = settings.config.model_copy(
        update={"ai": settings.config.ai.model_copy(update={"enabled": "off"})}
    )
    with pytest.raises(AiUnavailable, match="switched off"):
        run(debater(server, config=off))
    assert server.requests == []


# In the report --------------------------------------------------------------------


@pytest.fixture
def analyse(settings, database, debater):
    def go(server, news=True, debate=True, **answers):
        time = Time(NOW)
        words = ["earnings beat", "chips sell out", "wins award"]
        stories = [item(f"Nvidia {w}", published=NOW, days_old=0) for w in words]
        feed = NewsFeed(
            symbol="NVDA",
            source="finnhub",
            as_of=NOW,
            fetched_at=NOW,
            delayed=False,
            lookback_days=7,
            items=stories,
        )
        vendors = {
            "yfinance": FakeVendor("yfinance", time, **healthy(**answers)),
            "finnhub": FakeVendor("finnhub", time, **({"news": feed} if news else {})),
        }
        return Analyst(
            settings,
            MarketData(settings, database, vendors, now=time),
            database,
            now=time,
            sentiment=lambda headlines: [0.1 for _ in headlines],
            debater=debater(server) if debate else None,
        ).analyse("NVDA")

    return go


def test_adjustment_moves_news_only_and_both_scores_are_shown(analyse, settings):
    plain_run = analyse(Server(), debate=False)
    a = analyse(Server(manager=[verdict(news_adjustment=1)]))
    before, after = by_key(plain_run), by_key(a)
    assert before["news"].score == pytest.approx(6)
    assert after["news"].score == pytest.approx(7)
    for key in ("technical", "volume_pressure", "options"):
        assert after[key].score == before[key].score
    assert a.rules_overall == plain_run.overall
    text = report(a, settings)
    assert "News 6.0 → 7.0 (AI +1.0, headline 1)" in text
    assert "Without the AI adjustment" in text
    assert "### AI debate" in text


def test_ai_cannot_score_news_that_does_not_exist(analyse):
    manager = verdict(headlines=[], news_adjustment=0)
    no_cites = {"points": [{"text": "Momentum is clear.", "headlines": []}]}
    a = analyse(Server(manager=[manager], bull=[no_cites], bear=[no_cites]), news=False)
    assert a.debate
    assert by_key(a)["news"].score == 5
    assert by_key(a)["news"].missing


def test_yahoo_headlines_are_the_backup_for_us_news(settings, database):
    time = Time(NOW)
    stamp = {"symbol": "NVDA", "as_of": NOW, "fetched_at": NOW, "delayed": True}
    feeds = {
        name: NewsFeed(**stamp, source=name, lookback_days=7, items=[item(f"Nvidia via {name}")])
        for name in ("finnhub", "yfinance")
    }

    def source(**finnhub):
        vendors = {
            "yfinance": FakeVendor("yfinance", time, news=feeds["yfinance"]),
            "finnhub": FakeVendor("finnhub", time, **finnhub),
        }
        return MarketData(settings, database, vendors, now=time).news("NVDA")

    backup = source()
    assert backup.source == "yfinance"
    assert "finnhub: nothing" in backup.notes
    assert source(news=feeds["finnhub"]).source == "finnhub"


def test_ai_failure_leaves_the_rules_report_intact(analyse, settings):
    a = analyse(Server(bull=[error(500)]))
    assert a.debate is None
    assert a.overall == a.rules_overall
    assert "AI debate: off (Claude API error 500)" in report(a, settings)


def test_facts_contain_every_figure_the_ai_may_use(analyse):
    server = Server()
    analyse(server)
    sent = server.requests[0][1]["messages"][0]["content"]
    for expected in ("Technical score", "implied volatility", "Risk level", "1. Nvidia"):
        assert expected in sent
    assert "Strong Buy" not in sent
