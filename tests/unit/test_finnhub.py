from datetime import UTC, datetime

import httpx
import pytest

from luck_or_skill.data.base import NoData, NotConfigured, ProviderError, RateLimited, Transient
from luck_or_skill.data.providers.finnhub import FinnhubProvider

KEY = "made-up-value"
NOW = datetime(2026, 12, 18, 10, tzinfo=UTC)


def provider(handler):
    transport = httpx.MockTransport(handler)
    return FinnhubProvider(lambda f: f(), KEY, 7, transport=transport, now=lambda: NOW)


def replying(status=200, **kwargs):
    return provider(lambda _: httpx.Response(status, **kwargs))


def test_quote():
    data = {"c": 137.77, "pc": 123.28, "t": 1_797_627_600}
    quote = replying(json=data).quote("NVDA")
    assert quote.price == 137.77
    assert quote.change_pct == pytest.approx(11.754, abs=0.001)
    assert not quote.delayed


def test_key_travels_in_a_header_not_the_url():
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200, json={"c": 1, "pc": 1, "t": 1})

    provider(handler).quote("BRK-B")
    assert KEY not in str(seen[0].url)
    assert seen[0].headers["X-Finnhub-Token"] == KEY
    assert seen[0].url.params["symbol"] == "BRK.B"


def test_unknown_ticker_returns_zeros_which_means_no_data():
    with pytest.raises(NoData):
        replying(json={"c": 0, "pc": 0, "t": 0}).quote("NOPE")


@pytest.mark.parametrize(
    ("status", "expected"),
    [(401, ProviderError), (403, ProviderError), (429, RateLimited), (502, Transient)],
)
def test_errors_never_contain_the_key(status, expected):
    with pytest.raises(ProviderError) as caught:
        replying(status, text=f"bad token {KEY}").quote("NVDA")
    assert type(caught.value) is expected
    assert KEY not in str(caught.value)


def test_retry_after_is_passed_on():
    with pytest.raises(RateLimited) as caught:
        replying(429, headers={"Retry-After": "12"}).quote("NVDA")
    assert caught.value.retry_after == 12


def test_dropped_connection_is_worth_retrying():
    def handler(request):
        raise httpx.ConnectError("refused", request=request)

    with pytest.raises(Transient):
        provider(handler).quote("NVDA")


def test_news_is_filtered_and_newest_first():
    def story(day, url="https://example.com"):
        moment = datetime(2026, 12, day, 12, tzinfo=UTC).timestamp()
        return {
            "id": day,
            "headline": f"Day {day}",
            "datetime": moment,
            "url": url,
            "source": "Wire",
            "related": "NVDA",
        }

    feed = replying(json=[story(5), story(15), story(17), story(16, url="")]).news("NVDA")
    assert [i.id for i in feed.items] == ["17", "15"]
    assert feed.items[0].related == ["NVDA"]


def test_no_key_is_explained():
    with pytest.raises(NotConfigured, match="FINNHUB_API_KEY"):
        FinnhubProvider(lambda f: f(), None, 7)
