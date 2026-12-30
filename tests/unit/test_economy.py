"""Official figures: reading each agency's format, the sums, and staying up to date."""

import json
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import httpx
import pytest
from conftest import Time

from luck_or_skill.data.base import ProviderError
from luck_or_skill.economy.agencies import BLS_SERIES, Agencies
from luck_or_skill.economy.figures import SG, US, build_economy
from luck_or_skill.economy.store import SOURCES, EconomyData, refresh_due
from luck_or_skill.models import EconomicData, Missing, NewsFeed, Release, ReleaseCalendar
from luck_or_skill.render.markdown import AGENCY_NOTE, economy_text

NOW = datetime(2026, 12, 18, 14, tzinfo=UTC)
SINGAPORE = ZoneInfo("Asia/Singapore")


def agencies(answer, now=NOW):
    return Agencies(lambda _, f: f(), lambda: now, httpx.MockTransport(answer))


def months(values, year=2025):
    return [(date(year + i // 12, i % 12 + 1, 1), v) for i, v in enumerate(values)]


def data(agency, at=NOW, **series):
    return EconomicData(
        symbol=agency, source=agency, as_of=at, fetched_at=at, delayed=False, series=series
    )


def dates(*releases, at=NOW):
    return ReleaseCalendar(
        symbol="calendar",
        source="x",
        as_of=at,
        fetched_at=at,
        delayed=False,
        releases=[Release(name=n, agency=a, at=t) for n, a, t in releases],
    )


# Reading each format ---------------------------------------------------------------


def test_bls_skips_the_months_it_never_published():
    def answer(request):
        body = json.loads(request.content)
        assert set(body["seriesid"]) == set(BLS_SERIES.values())
        rows = [
            {"year": "2026", "period": "M11", "value": "336.040"},
            {"year": "2025", "period": "M10", "value": "-"},
            {"year": "2025", "period": "M13", "value": "1.0"},
        ]
        series = [{"seriesID": code, "data": rows} for code in body["seriesid"]]
        return httpx.Response(
            200, json={"status": "REQUEST_SUCCEEDED", "Results": {"series": series}}
        )

    assert agencies(answer).bls().series["cpi"] == [(date(2026, 11, 1), 336.04)]


def test_bls_daily_limit_is_an_error_not_an_empty_answer():
    refused = {"status": "REQUEST_NOT_PROCESSED", "message": ["limit"], "Results": {}}
    with pytest.raises(ProviderError, match="refused"):
        agencies(lambda _: httpx.Response(200, json=refused)).bls()


QUARTERS = (
    '%SeriesCode,Period,Value\nA191RL,2026Q2,"2.2"\nA191RL,2026Q3,"4.3"\nA191RLX,2026Q3,"9"\n'
)
MONTHLY = 'DPCERG,2026M10,"1,132.703"\nDPCCRG,2026M10,"131.312"\n'


def test_bea_downloads_again_only_after_a_change():
    asked = []

    def answer(request):
        asked.append(request.headers.get("if-modified-since"))
        if asked[-1]:
            return httpx.Response(304)
        text = QUARTERS if "DataQ" in request.url.path else MONTHLY
        return httpx.Response(
            200, text=text, headers={"last-modified": "Wed, 25 Nov 2026 13:30:08 GMT"}
        )

    source = agencies(answer)
    first = source.bea()
    assert first.series["gdp"] == [(date(2026, 4, 1), 2.2), (date(2026, 7, 1), 4.3)]
    assert first.series["pce"] == [(date(2026, 10, 1), 1132.703)]
    second = source.bea(first)
    assert asked[2:] == ["Wed, 25 Nov 2026 13:30:08 GMT"] * 2
    assert (second.series, second.as_of) == (first.series, first.as_of)


def test_treasury_in_early_january_uses_last_year():
    def answer(request):
        if "/2027/" in request.url.path:
            return httpx.Response(200, text="")
        return httpx.Response(
            200, text='Date,"2 Yr","10 Yr"\n12/31/2026,4.81,4.99\n12/30/2026,,4.9\n'
        )

    result = agencies(answer, datetime(2027, 1, 2, tzinfo=UTC)).treasury()
    assert result.series["yield_10"][-1] == (date(2026, 12, 31), 4.99)
    assert len(result.series["yield_2"]) == 1


def singstat(title):
    def answer(request):
        table = request.url.path.rsplit("/", 1)[1]
        number = request.url.params["seriesNoORrowNo"]
        titles = {
            "M213751": "All Items",
            "M213891": "Percent Change Over Corresponding Period Of Previous Year",
            "M015911": title,
            "M182342": "Total Unemployment Rate, (SA)",
        }
        key = "2026 3Q" if table in ("M015911", "M182342") else "2026 Oct"
        row = {
            "seriesNo": number,
            "rowText": titles[table],
            "columns": [{"key": key, "value": "6.1"}, {"key": "2026 Sep", "value": "na"}],
        }
        return httpx.Response(200, json={"Data": {"row": [row], "dataLastUpdated": "23/11/2026"}})

    return answer


def test_singstat():
    result = agencies(singstat("GDP In Chained (2015) Dollars")).singstat()
    assert result.series["sg_gdp"] == [(date(2026, 7, 1), 6.1)]
    assert result.series["sg_core"] == [(date(2026, 10, 1), 6.1)]


def test_singstat_refuses_growth_before_inflation():
    """The neighbouring table has the same shape but a very different number."""
    with pytest.raises(ProviderError, match="has changed"):
        agencies(singstat("GDP At Current Market Prices")).singstat()


BLS_ICS = (
    "BEGIN:VEVENT\r\nDTSTART;TZID=US-Eastern:20270113T083000\r\nSUMMARY:Consumer Price Index\r\n"
    "END:VEVENT\r\nBEGIN:VEVENT\r\nDTSTART;TZID=US-Eastern:20270114T083000\r\n"
    "SUMMARY:Something Else\r\nEND:VEVENT\r\n"
)
BEA_DATES = {
    "Gross Domestic Product": {"release_dates": ["2026-12-23T13:30:00+00:00"]},
    "Personal Income and Outlays": {"release_dates": []},
}


def meeting(month, days):
    return (
        f'<div class="fomc-meeting__month col"><strong>{month}</strong></div>'
        f'<div class="fomc-meeting__date col">{days}</div>'
    )


FOMC = (
    "<h4>2027 FOMC Meetings</h4>"
    + meeting("January", "26-27")
    + meeting("Apr/May", "30-1*")
    + meeting("June", "8 (unscheduled)")
)


def calendar_site(fed=FOMC):
    def answer(request):
        host = request.url.host
        if host == "www.bls.gov":
            return httpx.Response(200, text=BLS_ICS)
        if host == "apps.bea.gov":
            return httpx.Response(200, json=BEA_DATES)
        return httpx.Response(200, text=fed)

    return answer


def test_calendar_joins_three_agencies():
    found = [(r.name, r.at.astimezone(UTC)) for r in agencies(calendar_site()).calendar().releases]
    assert found == [
        ("Economic growth (GDP)", datetime(2026, 12, 23, 13, 30, tzinfo=UTC)),
        ("Inflation (CPI)", datetime(2027, 1, 13, 13, 30, tzinfo=UTC)),
        ("Fed interest rate decision", datetime(2027, 1, 27, 19, tzinfo=UTC)),
        ("Fed interest rate decision", datetime(2027, 5, 1, 18, tzinfo=UTC)),
    ]


def test_a_changed_calendar_page_is_noted():
    result = agencies(calendar_site(fed="<html>new design</html>")).calendar()
    assert len(result.releases) == 2
    assert "Fed" in result.notes[0]


def test_announcements_survive_one_broken_feed():
    feed = (
        "<rss><channel><item><title>FOMC &amp; statement</title>"
        "<link>https://www.federalreserve.gov/a</link>"
        "<pubDate>Wed, 9 Dec 2026 19:00:00 GMT</pubDate></item>"
        "<item><title>Bad link</title><link>javascript:alert(1)</link>"
        "<pubDate>Wed, 9 Dec 2026 19:00:00 GMT</pubDate></item>"
        "<item><title>Old</title><link>https://www.federalreserve.gov/b</link>"
        "<pubDate>Wed, 9 Sep 2026 19:00:00 GMT</pubDate></item></channel></rss>"
    )

    def answer(request):
        return httpx.Response(200, text=feed if "federalreserve" in request.url.host else "<oops")

    result = agencies(answer).announcements()
    assert [i.headline for i in result.items] == ["FOMC & statement"]
    assert "Bureau of Economic Analysis" in result.notes[0]


# The sums --------------------------------------------------------------------------


def test_inflation_is_against_the_same_month_a_year_before():
    economy = build_economy([data("bls", cpi=months([100] * 12 + [103.7]))], dates(), NOW)
    cpi = economy.get("cpi")
    assert cpi.value == pytest.approx(3.7)
    assert (cpi.show(cpi.value), cpi.when, cpi.previous) == ("3.7%", "Jan 2026", None)


def test_a_missing_month_leaves_a_gap_instead_of_a_guess():
    points = months([100, 101, 102] + [103] * 9 + [104, 105, 106])
    del points[1]  # February 2025 was never published
    cpi = build_economy([data("bls", cpi=points)], dates(), NOW).get("cpi")
    assert [day.month for day, _ in cpi.history] == [1, 3]


def test_jobs_are_shown_in_people_and_january_follows_december():
    points = [(date(2025, 12, 1), 159_000.0), (date(2026, 1, 1), 158_994.0)]
    jobs = build_economy([data("bls", jobs=points)], dates(), NOW).get("jobs")
    assert jobs.show(jobs.value) == "-6,000"


def test_direction_ignores_changes_too_small_to_see():
    points = [(date(2026, 9, 1), 4.31), (date(2026, 10, 1), 4.33)]
    figure = build_economy([data("bls", unemployment=points)], dates(), NOW).get("unemployment")
    assert figure.direction == "unchanged"
    assert figure.show(-0.04) == "0.0%"


def test_next_release_and_missing_figures():
    due = NOW + timedelta(days=5)
    calendar = dates(
        ("Economic growth (GDP)", "bea", NOW - timedelta(days=20)),
        ("Economic growth (GDP)", "bea", due),
    )
    economy = build_economy(
        [
            data("bea", gdp=[(date(2026, 7, 1), 4.3)]),
            Missing(symbol="bls", kind="official figures", reason="bls: server error 503"),
        ],
        calendar,
        NOW,
    )
    assert economy.get("gdp").next_release == due
    assert economy.get("gdp").when == "Q3 2026"
    assert "Inflation (CPI), United States" in economy.missing
    text = economy_text(economy, SINGAPORE)
    assert "23 Dec 2026 22:00" in text
    assert "server error 503" in text
    assert AGENCY_NOTE in text
    assert economy.of(SG) == []
    assert len(economy.of(US)) == 1


# Staying up to date ----------------------------------------------------------------


@pytest.mark.parametrize(
    ("fetched", "now", "due"),
    [
        (-30, -1, False),  # minutes from the release
        (-30, 0, True),
        (1, 5, False),
        (1, 12, True),  # the data service may lag the announcement
        (55, 62, False),
        (55, 55 + 180, True),
    ],
)
def test_figures_refresh_as_soon_as_a_release_is_out(fetched, now, due):
    at = NOW
    moments = [at + timedelta(minutes=m) for m in (fetched, now)]
    assert refresh_due(*moments, 3 * 3600, [at]) is due


class FakeAgencies:
    def __init__(self, time, broken=()):
        self.time, self.broken, self.calls = time, set(broken), []

    def __getattr__(self, name):
        if name.startswith("_"):
            raise AttributeError(name)

        def fetch(*_):
            self.calls.append(name)
            if name in self.broken:
                raise ProviderError(f"{name}: down")
            if name == "calendar":
                return dates(at=self.time())
            return data(name, self.time(), gdp=[(date(2026, 7, 1), 4.3)])

        return fetch


def test_saved_figures_are_reused_then_marked_stale_when_an_agency_is_down(settings, database):
    time = Time(NOW)
    source = FakeAgencies(time)
    store = EconomyData(settings, database, source, time)
    assert store.economy().get("gdp").value == 4.3
    store.economy()
    assert sorted(source.calls) == sorted(["calendar", *SOURCES])

    time.now += timedelta(hours=4)
    source.broken = {"bea"}
    bea = next(s for s in store.economy().sources if s.symbol == "bea")
    assert bea.stale
    assert bea.notes == ["bea: down"]

    time.now += timedelta(days=60)
    economy = store.economy()
    assert economy.get("gdp") is None
    assert any(isinstance(s, Missing) and s.symbol == "bea" for s in economy.sources)


def test_bls_daily_limit_is_never_reached(settings):
    """Every three hours, plus hourly bursts after a release, stays under 25 a day."""
    assert settings.config.rate_limits["bls"].per_day <= 25


def test_announcements_are_missing_when_both_feeds_are_down(settings, database):
    source = FakeAgencies(Time(NOW), broken={"announcements"})
    store = EconomyData(settings, database, source, Time(NOW))
    assert isinstance(store.announcements(), Missing)
    assert not isinstance(store.announcements(), NewsFeed)
