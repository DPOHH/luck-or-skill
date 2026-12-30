"""Builds src/luck_or_skill/whatif/history.csv: monthly official figures since 1960.

Run it again only to extend the file: python research/long_history.py
Everything comes from US government sources, whose statistics are public. It makes 7 of the 25
requests a day that the Bureau of Labor Statistics allows.

Columns: cpi, ppi and unemployment in %, gdp as the quarter's yearly pace, fed as the monthly
average of the federal funds rate, yield_10 as the last reading of the month.
"""

from __future__ import annotations

import csv
import io
import time
from datetime import date
from pathlib import Path

import httpx
import pandas as pd

from luck_or_skill.economy.agencies import BEA_FILES, BLS_URL, _bea_rows, _number

OUT = Path(__file__).resolve().parents[1] / "src" / "luck_or_skill" / "whatif" / "history.csv"
FIRST = 1960
# Final-demand PPI, the headline figure, starts in 2009. Finished goods stand in before that.
BLS = {
    "CUUR0000SA0": "cpi",
    "WPUFD4": "ppi_new",
    "WPUFD49207": "ppi_old",
    "LNS14000000": "unemployment",
}
FED = "https://www.federalreserve.gov/datadownload/Output.aspx"
DAILY_10_YEAR = "bcb44e57fb57efbe90002369321bfb3f"
MONTHLY_RATES = "d7e27b7b09a3a7feae95b9c61781fcd8"
http = httpx.Client(
    timeout=120,
    follow_redirects=True,
    headers={"User-Agent": "Mozilla/5.0 (compatible; personal research tool)"},
)


def bls() -> pd.DataFrame:
    points = {}
    this_year = date.today().year
    for start in range(FIRST, this_year + 1, 10):
        body = {"seriesid": list(BLS), "startyear": start, "endyear": min(start + 9, this_year)}
        body = {k: v if k == "seriesid" else str(v) for k, v in body.items()}
        reply = http.post(BLS_URL, json=body).json()
        assert reply["status"] == "REQUEST_SUCCEEDED", reply
        for series in reply["Results"]["series"]:
            for d in series["data"]:
                if d["period"] != "M13" and (value := _number(d["value"])) is not None:
                    day = pd.Period(f"{d['year']}-{d['period'][1:]}", "M")
                    points.setdefault(BLS[series["seriesID"]], {})[day] = value
        time.sleep(1)
    frame = pd.DataFrame(points).sort_index()
    frame = frame.reindex(pd.period_range(frame.index[0], frame.index[-1], freq="M"))
    change = (frame / frame.shift(12) - 1) * 100
    return pd.DataFrame(
        {
            "cpi": change["cpi"],
            "ppi": change["ppi_new"].combine_first(change["ppi_old"]),
            "unemployment": frame["unemployment"],
        }
    )


def gdp() -> pd.Series:
    """Each quarter's figure, repeated for its three months."""
    text = http.get(BEA_FILES + "NipaDataQ.txt").text
    rows = _bea_rows(text, {"A191RL": "gdp"})["gdp"]
    return pd.Series(
        {pd.Period(day, "M") + i: value for day, value in rows for i in range(3)}, name="gdp"
    )


def fed(series: str, column_has: str) -> pd.Series:
    params = {
        "rel": "H15",
        "series": series,
        "lastobs": "",
        "from": "",  # any date here makes the Fed send an empty file
        "to": "",
        "filetype": "csv",
        "label": "include",
        "layout": "seriescolumn",
    }
    rows = list(csv.reader(io.StringIO(http.get(FED, params=params).text)))
    head = next(i for i, row in enumerate(rows) if row and row[0] == "Time Period")
    column = next(i for i, name in enumerate(rows[0]) if column_has in name.lower())
    return pd.Series(
        {
            pd.Period(row[0][:7], "M"): value  # later days of a month replace earlier ones
            for row in rows[head + 1 :]
            if len(row) > column and (value := _number(row[column])) is not None
        }
    )


def main() -> None:
    others = {
        "gdp": gdp(),
        "fed": fed(MONTHLY_RATES, "federal funds"),
        "yield_10": fed(DAILY_10_YEAR, "10-year"),
    }
    frame = bls().assign(**others)  # last, because its requests are limited
    frame = frame[frame.index >= pd.Period("1961-01", "M")].dropna(how="all").round(2)
    OUT.parent.mkdir(exist_ok=True)
    frame.to_csv(OUT, index_label="month", lineterminator="\n")
    print(frame.iloc[[0, 12, 300, -3, -2, -1]], frame.isna().sum(), len(frame), sep="\n")


if __name__ == "__main__":
    main()
