"""Official statistics, straight from the agencies that publish them. All free, none needs a key."""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from collections.abc import Callable
from datetime import UTC, date, datetime, time, timedelta
from email.utils import format_datetime, parsedate_to_datetime
from html import unescape
from typing import Any
from zoneinfo import ZoneInfo

import httpx

from luck_or_skill.data.base import ProviderError, RateLimited, Transient
from luck_or_skill.models import EconomicData, NewsFeed, NewsItem, Point, Release, ReleaseCalendar

NEW_YORK, SINGAPORE = ZoneInfo("America/New_York"), ZoneInfo("Asia/Singapore")
HISTORY_YEARS = 6
NEWS_DAYS = 30

BLS_URL = "https://api.bls.gov/publicAPI/v1/timeseries/data/"
BLS_CALENDAR = "https://www.bls.gov/schedule/news_release/bls.ics"
BLS_SERIES = {
    "cpi": "CUUR0000SA0",
    "cpi_adjusted": "CUSR0000SA0",
    "core_cpi": "CUUR0000SA0L1E",
    "ppi": "WPUFD4",
    "core_ppi": "WPUFD49104",
    "unemployment": "LNS14000000",
    "jobs": "CES0000000001",
    "pay": "CES0500000003",
}
BEA_FILES = "https://apps.bea.gov/national/Release/TXT/"
BEA_CALENDAR = "https://apps.bea.gov/API/signup/release_dates.json"
BEA_NEWS = "https://apps.bea.gov/rss/rss.xml"
BEA_SERIES = {
    "gdp": ("NipaDataQ.txt", "A191RL"),
    "pce": ("NipaDataM.txt", "DPCERG"),
    "core_pce": ("NipaDataM.txt", "DPCCRG"),
}
NYFED_URL = "https://markets.newyorkfed.org/api/rates/unsecured/effr/search.json"
TREASURY_URL = (
    "https://home.treasury.gov/resource-center/data-chart-center/interest-rates/"
    "daily-treasury-rates.csv/{year}/all"
)
FED_CALENDAR = "https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm"
FED_NEWS = "https://www.federalreserve.gov/feeds/press_monetary.xml"
SINGSTAT_URL = "https://tablebuilder.singstat.gov.sg/api/table/tabledata/"
# Our name: (table, row number, how the row's title must start)
SINGSTAT_SERIES = {
    "sg_cpi": ("M213751", "1", "All Items"),
    "sg_core": ("M213891", "1.2", "Percent Change Over Corresponding Period Of Previous Year"),
    "sg_gdp": ("M015911", "1", "GDP In Chained"),  # after inflation
    "sg_unemployment": ("M182342", "1", "Total Unemployment Rate"),
}
# Calendar titles: what we call each release, and whose figures it updates.
RELEASES = {
    "Consumer Price Index": ("Inflation (CPI)", "bls"),
    "Producer Price Index": ("Producer prices (PPI)", "bls"),
    "Employment Situation": ("Jobs report", "bls"),
    "Gross Domestic Product": ("Economic growth (GDP)", "bea"),
    "Personal Income and Outlays": ("PCE inflation", "bea"),
}
FED_DECISION = "Fed interest rate decision"
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


class Agencies:
    """Each method returns one agency's figures."""

    def __init__(
        self,
        call: Callable[[str, Callable[[], Any]], Any],
        now: Callable[[], datetime],
        transport: httpx.BaseTransport | None = None,
    ):
        self._call = call
        self._now = now
        self._http = httpx.Client(
            timeout=60,
            follow_redirects=True,
            transport=transport,
            headers={"User-Agent": "Mozilla/5.0 (compatible; personal research tool)"},
        )

    def _get(self, agency: str, method: str, url: str, **options: Any) -> httpx.Response:
        return self._call(agency, lambda: self._request(agency, method, url, options))

    def _request(self, agency: str, method: str, url: str, options: dict) -> httpx.Response:
        try:
            reply = self._http.request(method, url, **options)
        except httpx.TransportError as error:
            raise Transient(f"{agency}: connection problem ({type(error).__name__})") from None
        if reply.status_code == 429:
            raise RateLimited(f"{agency}: too many requests")
        if reply.status_code >= 500:
            raise Transient(f"{agency}: server error {reply.status_code}")
        if reply.status_code not in (200, 304):
            raise ProviderError(f"{agency}: unexpected status {reply.status_code}")
        return reply

    def _data(self, agency: str, series: dict[str, list[Point]], as_of: datetime) -> EconomicData:
        first = date(self._now().year - HISTORY_YEARS, 1, 1)
        kept = {k: sorted(p for p in points if p[0] >= first) for k, points in series.items()}
        if not any(kept.values()):
            raise ProviderError(f"{agency}: the reply had no figures")
        return EconomicData(
            symbol=agency,
            source=agency,
            as_of=as_of,
            fetched_at=self._now(),
            delayed=False,
            series={k: points for k, points in kept.items() if points},
        )

    # Figures ----------------------------------------------------------------

    def bls(self, _: EconomicData | None = None) -> EconomicData:
        year = self._now().year
        wanted = {code: name for name, code in BLS_SERIES.items()}
        body = {"seriesid": list(wanted), "startyear": str(year - 5), "endyear": str(year)}
        reply = _json("BLS", self._get("bls", "POST", BLS_URL, json=body))
        if reply.get("status") != "REQUEST_SUCCEEDED":
            raise ProviderError("BLS: the request was refused, perhaps by its daily limit")
        series = {
            wanted[s["seriesID"]]: [
                (date(int(d["year"]), int(d["period"][1:]), 1), number)
                for d in s["data"]
                if d["period"] != "M13" and (number := _number(d["value"])) is not None
            ]
            for s in reply["Results"]["series"]
            if s["seriesID"] in wanted
        }
        return self._data("bls", series, self._now())

    def bea(self, previous: EconomicData | None = None) -> EconomicData:
        """Two large files, so they are downloaded again only when they have changed."""
        headers = {}
        if previous:
            headers["If-Modified-Since"] = format_datetime(
                previous.as_of.astimezone(UTC), usegmt=True
            )
        series, changed = dict(previous.series) if previous else {}, []
        for file in dict.fromkeys(f for f, _ in BEA_SERIES.values()):
            reply = self._get("bea", "GET", BEA_FILES + file, headers=headers)
            if reply.status_code == 304:
                continue
            stamp = reply.headers.get("last-modified")
            changed.append(parsedate_to_datetime(stamp) if stamp else self._now())
            wanted = {code: name for name, (f, code) in BEA_SERIES.items() if f == file}
            series |= _bea_rows(reply.text, wanted)
        return self._data("bea", series, max(changed) if changed else previous.as_of)

    def nyfed(self, _: EconomicData | None = None) -> EconomicData:
        today = self._now().date()
        dates = {"startDate": str(today - timedelta(days=3 * 365)), "endDate": str(today)}
        rows = _json("New York Fed", self._get("nyfed", "GET", NYFED_URL, params=dates))
        series: dict[str, list[Point]] = {"fed_low": [], "fed_high": []}
        for row in rows["refRates"]:
            for name, field in (("fed_low", "targetRateFrom"), ("fed_high", "targetRateTo")):
                if (number := _number(row.get(field))) is not None:
                    series[name].append((date.fromisoformat(row["effectiveDate"]), number))
        return self._data("nyfed", series, _last_day(series))

    def treasury(self, _: EconomicData | None = None) -> EconomicData:
        year = self._now().year
        series: dict[str, list[Point]] = {"yield_2": [], "yield_10": []}
        for y in (year - 1, year):
            params = {
                "type": "daily_treasury_yield_curve",
                "field_tdr_date_value": str(y),
                "_format": "csv",
            }
            text = self._get("treasury", "GET", TREASURY_URL.format(year=y), params=params).text
            lines = text.replace('"', "").splitlines()
            columns = lines[0].split(",") if lines else []
            if "2 Yr" not in columns or "10 Yr" not in columns:
                continue  # the first days of January have no rows yet
            places = {"yield_2": columns.index("2 Yr"), "yield_10": columns.index("10 Yr")}
            for cells in (line.split(",") for line in lines[1:] if line):
                month, day, full_year = map(int, cells[0].split("/"))
                for name, i in places.items():
                    if (number := _number(cells[i])) is not None:
                        series[name].append((date(full_year, month, day), number))
        return self._data("treasury", series, _last_day(series))

    def singstat(self, _: EconomicData | None = None) -> EconomicData:
        series, updated = {}, []
        for name, (table, number, title) in SINGSTAT_SERIES.items():
            params = {"seriesNoORrowNo": number, "limit": "3000"}
            reply = self._get("singstat", "GET", SINGSTAT_URL + table, params=params)
            data = _json("SingStat", reply)["Data"]
            row = next((r for r in data["row"] if r["seriesNo"] == number), None)
            if row is None or not row["rowText"].upper().startswith(title.upper()):
                raise ProviderError(f"SingStat: table {table} has changed")
            series[name] = [
                (_period(c["key"]), value)
                for c in row["columns"]
                if (value := _number(c["value"])) is not None
            ]
            day, month, year = map(int, data["dataLastUpdated"].split("/"))
            updated.append(datetime(year, month, day, tzinfo=SINGAPORE))
        return self._data("singstat", series, max(updated))

    # Dates and announcements --------------------------------------------------

    def calendar(self) -> ReleaseCalendar:
        """When the next figures come out. An agency that can't be read is noted, not guessed."""
        releases, notes = [], []
        readers = (("BLS", self._bls_dates), ("BEA", self._bea_dates), ("Fed", self._fed_dates))
        for agency, read in readers:
            try:
                found = read()
            except ProviderError as error:
                notes.append(str(error))
                continue
            except (KeyError, ValueError, IndexError, TypeError):
                found = []
            if not found:
                notes.append(f"{agency}: its calendar has changed, so its dates are missing")
            releases += found
        if not releases:
            raise ProviderError("; ".join(notes))
        now = self._now()
        return ReleaseCalendar(
            symbol="calendar",
            source="BLS, BEA and Federal Reserve",
            as_of=now,
            fetched_at=now,
            delayed=False,
            notes=notes,
            releases=sorted(releases, key=lambda r: r.at),
        )

    def _bls_dates(self) -> list[Release]:
        text = self._get("bls_site", "GET", BLS_CALENDAR).text
        found = []
        for event in text.split("BEGIN:VEVENT")[1:]:
            start = re.search(r"DTSTART;TZID=US-Eastern:(\d{8})T(\d{6})", event)
            title = re.search(r"SUMMARY:(.*)", event)
            if start and title and title[1].strip() in RELEASES:
                name, agency = RELEASES[title[1].strip()]
                at = datetime.combine(
                    date.fromisoformat(start[1]), time.fromisoformat(start[2]), NEW_YORK
                )
                found.append(Release(name=name, agency=agency, at=at))
        return found

    def _bea_dates(self) -> list[Release]:
        dates = _json("BEA", self._get("bea", "GET", BEA_CALENDAR))
        return [
            Release(name=RELEASES[title][0], agency="bea", at=at)
            for title in ("Gross Domestic Product", "Personal Income and Outlays")
            for at in dates[title]["release_dates"]
        ]

    def _fed_dates(self) -> list[Release]:
        """The decision comes out at 2 pm New York time on a meeting's last day."""
        page = self._get("fed", "GET", FED_CALENDAR).text
        parts = re.split(r"(\d{4}) FOMC Meetings", page)[1:]
        found = []
        for year, text in zip(parts[::2], parts[1::2], strict=True):
            meetings = re.findall(
                r"fomc-meeting__month[^>]*>\s*<strong>([^<]+)</strong>.*?"
                r"fomc-meeting__date[^>]*>\s*([^<]+)<",
                text,
                re.DOTALL,
            )
            for month, days in meetings:
                last = re.fullmatch(r"(?:\d+-)?(\d+)\*?", days.strip())
                if last is None:
                    continue  # unscheduled calls and notation votes
                number = MONTHS.index(month.split("/")[-1].strip()[:3]) + 1
                at = datetime.combine(date(int(year), number, int(last[1])), time(14), NEW_YORK)
                found.append(Release(name=FED_DECISION, agency="nyfed", at=at))
        return found

    def announcements(self) -> NewsFeed:
        """The Fed's and BEA's own press releases."""
        now = self._now()
        items, notes = [], []
        for agency, url, publisher in (
            ("fed", FED_NEWS, "Federal Reserve"),
            ("bea", BEA_NEWS, "US Bureau of Economic Analysis"),
        ):
            try:
                items += _rss(self._get(agency, "GET", url).content, publisher)
            except ProviderError as error:
                notes.append(str(error))
            except (ET.ParseError, ValueError, TypeError):
                notes.append(f"{publisher}: its news feed couldn't be read")
        if len(notes) == 2:
            raise ProviderError("; ".join(notes))
        recent = [i for i in items if i.published >= now - timedelta(days=NEWS_DAYS)]
        return NewsFeed(
            symbol="announcements",
            source="Federal Reserve and BEA",
            as_of=now,
            fetched_at=now,
            delayed=False,
            notes=notes,
            lookback_days=NEWS_DAYS,
            items=sorted(recent, key=lambda i: i.published, reverse=True),
        )


def _json(agency: str, reply: httpx.Response) -> dict:
    try:
        return reply.json()
    except ValueError:
        raise ProviderError(f"{agency}: the reply was not JSON") from None


def _number(value: Any) -> float | None:
    """A float, or None for the blanks and dashes agencies use for figures they don't have."""
    try:
        return float(str(value).replace(",", ""))
    except ValueError:
        return None


def _period(text: str) -> date:
    """The first day of "2026 Oct", "2026 3Q", "2026M10" or "2026Q3"."""
    if found := re.fullmatch(r"(\d{4})\s?(?:Q([1-4])|([1-4])Q)", text):
        return date(int(found[1]), int(found[2] or found[3]) * 3 - 2, 1)
    if found := re.fullmatch(r"(\d{4})M(\d\d)", text):
        return date(int(found[1]), int(found[2]), 1)
    year, month = text.split()
    return date(int(year), MONTHS.index(month[:3]) + 1, 1)


def _bea_rows(text: str, wanted: dict[str, str]) -> dict[str, list[Point]]:
    """Rows look like: A191RL,2026Q3,"4.3" """
    found = {}
    for code, name in wanted.items():
        rows = re.findall(rf'^{code},(\w+),"([^"]*)"', text, re.MULTILINE)
        found[name] = [
            (_period(period), value) for period, v in rows if (value := _number(v)) is not None
        ]
        if not found[name]:
            raise ProviderError(f"BEA: {code} is missing from its file")
    return found


def _last_day(series: dict[str, list[Point]]) -> datetime:
    days = [p[0] for points in series.values() for p in points]
    return datetime.combine(max(days, default=date(2000, 1, 1)), time(16), NEW_YORK)


def _rss(content: bytes, publisher: str) -> list[NewsItem]:
    items = []
    for entry in ET.fromstring(content).iter("item"):
        title, link, stamp = (
            (entry.findtext(k) or "").strip() for k in ("title", "link", "pubDate")
        )
        if not (title and link.startswith("https://") and stamp):
            continue
        published = parsedate_to_datetime(stamp)
        if published.tzinfo is None:
            published = published.replace(tzinfo=UTC)
        summary = re.sub(r"<[^>]+>", " ", unescape(entry.findtext("description") or ""))
        items.append(
            NewsItem(
                id=link,
                headline=unescape(title),
                summary=" ".join(summary.split()),
                publisher=publisher,
                url=link,
                published=published,
            )
        )
    return items
