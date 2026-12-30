"""Every chart drawn here, in one palette that was checked for colour-blind readers."""

from __future__ import annotations

import json

import altair as alt
import pandas as pd

from luck_or_skill.economy.figures import Figure, period_name
from luck_or_skill.game import AHEAD, SHOWN, YOU, Round
from luck_or_skill.indicators.levels import Levels
from luck_or_skill.indicators.series import sma
from luck_or_skill.indicators.value import FairValue
from luck_or_skill.report_card.results import ALL, Result
from luck_or_skill.whatif.model import Outcome, season

CASES = ("Bear case", "Middle", "Bull case")

LIGHT = {"ink": "#21323b", "muted": "#55707b", "grid": "#e3ebee", "track": "#cfe6e4"}
DARK = {"ink": "#e4edf0", "muted": "#93aab3", "grid": "#263c46", "track": "#1f4a4c"}
LIGHT |= {"surface": "#ffffff", "series": ["#00897b", "#d9692a", "#5b5bd6"]}
DARK |= {"surface": "#182a32", "series": ["#1fa596", "#e0743a", "#7c7bea"]}


def _finish(chart: alt.LayerChart, colour: dict, height: int) -> alt.LayerChart:
    return (
        chart.properties(height=height)
        .configure_axis(
            gridColor=colour["grid"],
            domainColor=colour["grid"],
            labelColor=colour["muted"],
            titleColor=colour["muted"],
        )
        .configure_legend(labelColor=colour["ink"])
        .configure_view(strokeWidth=0)
    )


def levels_chart(
    frame: pd.DataFrame, levels: Levels, likely: tuple[float, float] | None, dark: bool
) -> alt.LayerChart:
    """Six months of closes over the support and resistance zones."""
    colour = DARK if dark else LIGHT
    closes = frame["close"].iloc[-126:]
    line = pd.DataFrame({"Date": pd.DatetimeIndex(closes.index.date), "Close": closes.to_numpy()})
    start, end = line["Date"].iloc[0], line["Date"].iloc[-1] + pd.Timedelta(days=28)
    thin = 0.05 * levels.atr  # so that a zone at a single price can still be seen
    inside = [("Price is in this zone", levels.inside)] if levels.inside else []
    zones = pd.DataFrame(
        [
            {
                "Zone": name,
                "From": z.low,
                "To": z.high,
                "low": z.low - thin,
                "high": z.high + thin,
                "Turns": z.turns,
                "start": start,
                "end": end,
            }
            for name, z in (
                *(("Resistance", z) for z in levels.resistances),
                *inside,
                *(("Support", z) for z in levels.supports),
            )
        ]
    )
    x = alt.X("Date:T", title=None, axis=alt.Axis(format="%b %Y", grid=False, tickCount=6))
    scale = alt.Scale(zero=False)
    y = alt.Y("Close:Q", title=None, scale=scale, axis=alt.Axis(format=",.0f"))
    names = ["Support", "Resistance", "Price is in this zone"]
    colours = [colour["series"][2], colour["series"][1], colour["muted"]]
    layers = []
    if len(zones):
        layers.append(
            alt.Chart(zones)
            .mark_rect(opacity=0.35)
            .encode(
                x="start:T",
                x2="end:T",
                y=alt.Y("low:Q", scale=scale, title=None),
                y2="high:Q",
                color=alt.Color(
                    "Zone:N",
                    scale=alt.Scale(domain=names, range=colours),
                    legend=alt.Legend(title=None, orient="top"),
                ),
                tooltip=[
                    "Zone",
                    alt.Tooltip("From", format=",.2f"),
                    alt.Tooltip("To", format=",.2f"),
                    "Turns",
                ],
            )
        )
    layers.append(
        alt.Chart(line)
        .mark_line(color=colour["series"][0], strokeWidth=2)
        .encode(
            x=x,
            y=y,
            tooltip=[
                alt.Tooltip("Date:T", format="%d %b %Y"),
                alt.Tooltip("Close:Q", format=",.2f"),
            ],
        )
    )
    if likely:
        bar = pd.DataFrame({"Date": [end], "Low": [likely[0]], "High": [likely[1]]})
        layers.append(
            alt.Chart(bar)
            .mark_rule(color=colour["ink"], strokeWidth=3)
            .encode(
                x="Date:T",
                y=alt.Y("Low:Q", scale=scale),
                y2="High:Q",
                tooltip=[alt.Tooltip("Low", format=",.2f"), alt.Tooltip("High", format=",.2f")],
            )
        )
    return (
        alt.layer(*layers)
        .properties(height=340)
        .configure_axis(
            gridColor=colour["grid"], domainColor=colour["grid"], labelColor=colour["muted"]
        )
        .configure_legend(labelColor=colour["ink"])
        .configure_view(strokeWidth=0)
    )


def figure_chart(figure: Figure, dark: bool) -> alt.LayerChart:
    """One official figure over time, with a line at zero when it crosses it."""
    colour = DARK if dark else LIGHT
    points = pd.DataFrame(
        {
            "Date": pd.to_datetime([day for day, _ in figure.history]),
            "Value": [value for _, value in figure.history],
            "For": [period_name(day, figure.rule.period) for day, _ in figure.history],
            "Figure": [figure.show(value) for _, value in figure.history],
        }
    )
    label = "datum.label + '%'" if figure.rule.unit == "%" else "datum.label"
    if figure.rule.unit == "jobs":
        label = "datum.label + 'k'"
    x = alt.X("Date:T", title=None, axis=alt.Axis(format="%b %Y", grid=False, tickCount=6))
    y = alt.Y("Value:Q", title=None, scale=alt.Scale(zero=False), axis=alt.Axis(labelExpr=label))
    tips = [alt.Tooltip("For:N"), alt.Tooltip("Figure:N", title=figure.rule.name)]
    base = alt.Chart(points).encode(x=x, y=y)
    near = alt.selection_point(nearest=True, on="pointerover", fields=["Date"], empty=False)
    line = base.mark_line(
        color=colour["series"][0],
        strokeWidth=2,
        interpolate="step-after" if figure.rule.key == "fed" else "linear",
    )
    dots = (
        base.mark_circle(size=80, color=colour["series"][0])
        .encode(opacity=alt.condition(near, alt.value(1), alt.value(0)), tooltip=tips)
        .add_params(near)
    )
    layers = [line, dots]
    if points["Value"].min() < 0 < points["Value"].max():
        zero = alt.Chart(pd.DataFrame({"Value": [0]})).mark_rule(color=colour["muted"])
        layers.insert(0, zero.encode(y="Value:Q"))
    return (
        alt.layer(*layers)
        .properties(height=300)
        .configure_axis(
            gridColor=colour["grid"], domainColor=colour["grid"], labelColor=colour["muted"]
        )
        .configure_view(strokeWidth=0)
    )


def price_chart(frame: pd.DataFrame, dark: bool, days: int = 252) -> alt.LayerChart:
    """One year of daily closes with the 50- and 200-day averages."""
    colour = DARK if dark else LIGHT
    names = ["Close", "50-day average", "200-day average"]
    close = frame["close"]
    wide = pd.DataFrame(
        dict(zip(names, (close, sma(close, 50), sma(close, 200)), strict=True))
    ).iloc[-days:]
    wide.index = pd.DatetimeIndex(wide.index.date, name="Date")
    wide = wide.reset_index()
    long = wide.melt("Date", var_name="Series", value_name="Price").dropna()

    x = alt.X("Date:T", title=None, axis=alt.Axis(format="%b %Y", grid=False, tickCount=6))
    y = alt.Y("Price:Q", title=None, scale=alt.Scale(zero=False), axis=alt.Axis(format=",.0f"))
    lines = (
        alt.Chart(long)
        .mark_line(strokeWidth=2, strokeJoin="round", strokeCap="round")
        .encode(
            x=x,
            y=y,
            color=alt.Color(
                "Series:N",
                scale=alt.Scale(domain=names, range=colour["series"]),
                legend=alt.Legend(title=None, orient="top"),
            ),
        )
    )
    nearest = alt.selection_point(nearest=True, on="pointerover", fields=["Date"], empty=False)
    tips = [alt.Tooltip("Date:T", format="%d %b %Y")]
    tips += [alt.Tooltip(f"{n}:Q", format=",.2f") for n in names]
    crosshair = (
        alt.Chart(wide)
        .mark_rule(color=colour["muted"])
        .encode(
            x=x,
            tooltip=tips,
            opacity=alt.condition(nearest, alt.value(0.6), alt.value(0)),
        )
        .add_params(nearest)
    )
    return (
        (lines + crosshair)
        .properties(height=420)
        .configure_axis(
            gridColor=colour["grid"], domainColor=colour["grid"], labelColor=colour["muted"]
        )
        .configure_legend(labelColor=colour["ink"])
        .configure_view(strokeWidth=0)
    )


def compared(r: Result) -> float | None:
    return r.average if r.against_spy is None else r.against_spy


def bucket_limits(results: list[Result]) -> tuple[float, float]:
    """One scale for all three horizons, so their bars can be compared."""
    ends = [0.0]
    for r in results:
        middle, margin = compared(r), r.margin or 0
        ends += [middle - margin, middle + margin]
    room = (max(ends) - min(ends)) * 0.12  # space for the labels
    return min(ends) - room, max(ends) + room


def bucket_chart(results: list[Result], limits: tuple[float, float], dark: bool) -> alt.LayerChart:
    """Average return per score bucket, with a rough margin of error."""
    colour = DARK if dark else LIGHT
    rows = pd.DataFrame(
        [
            {
                "Score bucket": r.bucket,
                "Return": compared(r),
                "low": None if r.margin is None else compared(r) - r.margin,
                "high": None if r.margin is None else compared(r) + r.margin,
                "Days scored": r.days,
                "Separate periods": r.periods,
                "Evidence": r.evidence,
                "label": "not enough data" if r.average is None else f"{compared(r):+.1f}%",
                "at": 0 if r.average is None else max(compared(r) + (r.margin or 0), 0),
            }
            for r in results
        ]
    )
    y = alt.Y(
        "Score bucket:N",
        sort=None,
        title=None,
        axis=alt.Axis(
            domain=False, ticks=False, labelColor=colour["ink"], labelLimit=120, labelOverlap=False
        ),
    )
    scale = alt.Scale(domain=list(limits), nice=False)
    axis = alt.Axis(title="%", format="+.0f", tickCount=4, labelColor=colour["muted"])
    base = alt.Chart(rows).encode(
        y=y,
        tooltip=[
            "Score bucket",
            alt.Tooltip("Return", format="+.2f", title="Return, %"),
            alt.Tooltip("Days scored", format=","),
            "Separate periods",
            "Evidence",
        ],
    )
    bars = base.mark_bar(size=18, cornerRadiusEnd=4).encode(
        x=alt.X("Return:Q", scale=scale, axis=axis),
        color=alt.condition(
            alt.datum["Score bucket"] == ALL,
            alt.value(colour["muted"]),
            alt.value(colour["series"][0]),
        ),
    )
    margins = base.mark_rule(color=colour["ink"], strokeWidth=1.5).encode(
        x=alt.X("low:Q", scale=scale), x2="high:Q"
    )
    labels = base.mark_text(align="left", dx=5, color=colour["ink"]).encode(
        x=alt.X("at:Q", scale=scale), text="label:N"
    )
    zero = alt.Chart().mark_rule(color=colour["muted"]).encode(x=alt.datum(0, scale=scale))
    return (
        (bars + margins + zero + labels)
        .properties(height=190)
        .configure_axis(gridColor=colour["grid"], domainColor=colour["grid"])
        .configure_view(strokeWidth=0)
    )


def outcome_chart(outcome: Outcome, dark: bool) -> alt.LayerChart:
    """Every similar period as a dot, placed by what the market did."""
    colour = DARK if dark else LIGHT
    worst, best = outcome.worst, outcome.best
    rows = []
    for e in sorted(outcome.episodes, key=lambda e: e.market):
        case = CASES[0] if e in worst else CASES[2] if e in best else CASES[1]
        rows.append(
            {
                "Case": case,
                "S&P 500, %": e.market,
                "Period": f"{season(e.first)} to {season(e.last)}",
                "US recession": "yes" if e.recession else "no",
            }
        )
    spread = max(abs(r["S&P 500, %"]) for r in rows) * 1.15
    x = alt.X(
        "S&P 500, %:Q",
        title="What the S&P 500 did, %",
        scale=alt.Scale(domain=[-spread, spread]),
        axis=alt.Axis(format="+.0f", tickCount=7),
    )
    y = alt.Y("Case:N", title=None, sort=list(CASES), axis=alt.Axis(labelColor=colour["ink"]))
    dots = (
        alt.Chart(pd.DataFrame(rows))
        .mark_circle(size=190, opacity=0.85, stroke=colour["surface"], strokeWidth=2)
        .encode(
            x=x,
            y=y,
            color=alt.Color(
                "Case:N",
                scale=alt.Scale(
                    domain=list(CASES),
                    range=[colour["series"][1], colour["muted"], colour["series"][0]],
                ),
                legend=None,
            ),
            tooltip=["Period", alt.Tooltip("S&P 500, %", format="+.1f"), "US recession"],
        )
    )
    zero = alt.Chart().mark_rule(color=colour["muted"]).encode(x=alt.datum(0))
    return _finish(zero + dots, colour, 190)


def value_chart(value: FairValue, price: float, dark: bool) -> alt.LayerChart:
    """Each method's low to high, its middle, and today's price as an upright line."""
    colour = DARK if dark else LIGHT
    rows = pd.DataFrame(
        [
            {"Method": e.name, "Low": e.low, "Middle": e.middle, "High": e.high}
            for e in value.estimates
        ]
    )
    tips = ["Method", *(alt.Tooltip(c, format=",.2f") for c in ("Low", "Middle", "High"))]
    scale = alt.Scale(zero=False, nice=True, padding=12)
    y = alt.Y("Method:N", title=None, axis=alt.Axis(labelColor=colour["ink"], labelLimit=170))
    base = alt.Chart(rows).encode(y=y, tooltip=tips)
    bars = base.mark_bar(size=14, cornerRadius=7, color=colour["track"]).encode(
        x=alt.X("Low:Q", title=None, scale=scale, axis=alt.Axis(format=",.0f")), x2="High:Q"
    )
    dots = base.mark_circle(
        size=170, opacity=1, color=colour["series"][0], stroke=colour["surface"], strokeWidth=2
    ).encode(x=alt.X("Middle:Q", scale=scale))
    now = pd.DataFrame({"Price now": [price], "label": ["Price now"]})
    line = (
        alt.Chart(now)
        .mark_rule(color=colour["series"][1], strokeWidth=2)
        .encode(x="Price now:Q", tooltip=[alt.Tooltip("Price now", format=",.2f")])
    )
    name = (
        alt.Chart(now)
        .mark_text(color=colour["ink"], dy=-8, baseline="bottom")
        .encode(x="Price now:Q", y=alt.value(0), text="label")
    )
    return _finish(bars + dots + line + name, colour, 60 + 46 * len(rows))


def volume_chart(frame: pd.DataFrame, dark: bool, days: int = 60) -> alt.LayerChart:
    """Daily volume, coloured by whether the price rose, with its 20-day average."""
    colour = DARK if dark else LIGHT
    part = pd.DataFrame(
        {
            "Volume": frame["volume"],
            "Day": ["Price rose" if up else "Price fell" for up in frame["close"].diff() >= 0],
            "20-day average": frame["volume"].rolling(20).mean(),
        }
    ).iloc[-days:]
    part.insert(0, "Date", pd.DatetimeIndex(part.index.date))
    x = alt.X("Date:T", title=None, axis=alt.Axis(format="%d %b", grid=False, tickCount=6))
    y = alt.Y("Volume:Q", title=None, axis=alt.Axis(format="~s", tickCount=4))
    tips = [
        alt.Tooltip("Date:T", format="%d %b %Y"),
        alt.Tooltip("Volume:Q", format=",.0f"),
        "Day",
        alt.Tooltip("20-day average:Q", format=",.0f"),
    ]
    bars = (
        alt.Chart(part)
        .mark_bar(size=5, cornerRadiusEnd=2)
        .encode(
            x=x,
            y=y,
            tooltip=tips,
            color=alt.Color(
                "Day:N",
                scale=alt.Scale(
                    domain=["Price rose", "Price fell"],
                    range=[colour["series"][0], colour["series"][1]],
                ),
                legend=alt.Legend(title=None, orient="top"),
            ),
        )
    )
    line = (
        alt.Chart(part)
        .mark_line(color=colour["ink"], strokeWidth=2)
        .encode(x=x, y="20-day average:Q")
    )
    return _finish(bars + line, colour, 220)


def growth_chart(rows: pd.DataFrame, dark: bool) -> alt.LayerChart:
    """Money put in and what it grew to. Columns: Year, Paid in, Growth."""
    colour = DARK if dark else LIGHT
    names = ["Paid in", "Growth"]
    long = rows.melt("Year", names, "Part", "Amount")
    chart = (
        alt.Chart(long)
        .mark_bar(size=14)
        .encode(
            x=alt.X("Year:O", axis=alt.Axis(labelAngle=0, labelOverlap=True, grid=False)),
            y=alt.Y("Amount:Q", title=None, axis=alt.Axis(format="~s", tickCount=4)),
            color=alt.Color(
                "Part:N",
                scale=alt.Scale(domain=names, range=[colour["series"][2], colour["series"][0]]),
                legend=alt.Legend(title=None, orient="top"),
            ),
            order=alt.Order("Part:N", sort="descending"),
            tooltip=["Year", "Part", alt.Tooltip("Amount:Q", format=",.0f")],
        )
    )
    return _finish(alt.layer(chart), colour, 260)


def luck_chart(rows: pd.DataFrame, dark: bool) -> alt.LayerChart:
    """How many coin flippers get each number right. Columns: Right out of 10, People."""
    colour = DARK if dark else LIGHT
    bars = (
        alt.Chart(rows)
        .mark_bar(size=22, cornerRadiusEnd=4)
        .encode(
            x=alt.X("Right out of 10:O", axis=alt.Axis(labelAngle=0, grid=False)),
            y=alt.Y("People:Q", title="People", axis=alt.Axis(tickCount=4)),
            color=alt.condition(
                alt.datum["Right out of 10"] >= 8,
                alt.value(colour["series"][1]),
                alt.value(colour["track"]),
            ),
            tooltip=["Right out of 10", alt.Tooltip("People:Q", format=",.0f")],
        )
    )
    return _finish(alt.layer(bars), colour, 220)


def payoff_chart(rows: pd.DataFrame, dark: bool) -> alt.LayerChart:
    """Profit or loss at each share price. Columns: Share price, Result."""
    colour = DARK if dark else LIGHT
    line = (
        alt.Chart(rows)
        .mark_line(color=colour["series"][0], strokeWidth=3)
        .encode(
            x=alt.X(
                "Share price:Q", title="Share price on the last day", scale=alt.Scale(zero=False)
            ),
            y=alt.Y("Result:Q", title="Profit or loss per share"),
            tooltip=[
                alt.Tooltip("Share price:Q", format=",.0f"),
                alt.Tooltip("Result:Q", format="+,.2f"),
            ],
        )
    )
    zero = alt.Chart().mark_rule(color=colour["muted"]).encode(y=alt.datum(0))
    return _finish(zero + line, colour, 240)


def game_chart(r: Round, reveal: bool, dark: bool) -> alt.LayerChart:
    """The hidden stock up to the question. The days after it stay out until the answer is in."""
    colour = DARK if dark else LIGHT
    known = pd.DataFrame({"Day": range(-SHOWN, 1), "Change": r.before})
    x = alt.X(
        "Day:Q",
        title="Trading days before and after the question",
        scale=alt.Scale(domain=[-SHOWN, AHEAD], nice=False),
        axis=alt.Axis(grid=False, tickCount=7),
    )
    y = alt.Y(
        "Change:Q",
        title=None,
        axis=alt.Axis(labelExpr="(datum.value == 0 ? '0' : format(datum.value, '+.0f')) + '%'"),
    )
    tips = ["Day", alt.Tooltip("Change", format="+.1f", title="Against day 0, %")]
    before = (
        alt.Chart(known)
        .mark_line(color=colour["series"][0], strokeWidth=2)
        .encode(x=x, y=y, tooltip=tips)
    )
    room = pd.DataFrame({"start": [0], "end": [AHEAD]})
    ahead = (
        alt.Chart(room)
        .mark_rect(color=colour["track"], opacity=0.45)
        .encode(x=alt.X("start:Q"), x2="end:Q")
    )
    if reveal:
        later = pd.DataFrame({"Day": range(AHEAD + 1), "Change": (0.0, *r.after)})
        line = colour["series"][2 if r.went_up else 1]
        after = alt.Chart(later).mark_line(color=line, strokeWidth=3).encode(x=x, y=y, tooltip=tips)
        end = (
            alt.Chart(later.iloc[-1:])
            .mark_circle(size=90, color=line, opacity=1)
            .encode(x=x, y=y, tooltip=tips)
        )
        layers = [ahead, before, after, end]
    else:
        spot = pd.DataFrame({"Day": [AHEAD / 2], "Text": ["?"]})
        mark = (
            alt.Chart(spot)
            .mark_text(size=40, fontWeight="bold", color=colour["muted"])
            .encode(x=x, y=alt.value(130), text="Text")
        )
        layers = [ahead, before, mark]
    return _finish(alt.layer(*layers), colour, 320)


def players_chart(right: dict[str, int], rounds: int, dark: bool) -> alt.LayerChart:
    """Right answers for each player, yours in its own colour."""
    colour = DARK if dark else LIGHT
    rows = pd.DataFrame({"Player": list(right), "Right": list(right.values())})
    base = alt.Chart(rows).encode(
        y=alt.Y("Player:N", sort=None, title=None,
                axis=alt.Axis(domain=False, ticks=False, labelColor=colour["ink"], labelLimit=140)),
        x=alt.X("Right:Q", title=f"Right answers out of {rounds}",
                scale=alt.Scale(domain=[0, rounds], nice=False), axis=alt.Axis(tickMinStep=1)),
        tooltip=["Player", "Right"],
    )  # fmt: skip
    bars = base.mark_bar(size=20, cornerRadiusEnd=4).encode(
        color=alt.condition(
            alt.datum["Player"] == YOU,
            alt.value(colour["series"][0]),
            alt.value(colour["muted"]),
        )
    )
    labels = base.mark_text(align="left", dx=6, color=colour["ink"]).encode(text="Right:Q")
    return _finish(bars + labels, colour, 170)


def years_chart(years: dict[int, float], dark: bool) -> alt.LayerChart:
    """How far high scores beat low ones in each year. Below zero, the low ones did better."""
    colour = DARK if dark else LIGHT
    names = ["High scores did better", "Low scores did better"]
    rows = pd.DataFrame(
        {
            "Year": [str(year) for year in years],
            "Gap": list(years.values()),
            "Result": [names[gap <= 0] for gap in years.values()],
            "Text": [f"{gap:+.1f}" for gap in years.values()],
        }
    )
    x = alt.X("Year:O", title=None, axis=alt.Axis(labelAngle=0, grid=False, orient="bottom"))
    y = alt.Y("Gap:Q", title="Gap, points", axis=alt.Axis(format="+.0f", tickCount=5))
    base = alt.Chart(rows).encode(
        x=x, y=y, tooltip=["Year", alt.Tooltip("Gap", format="+.2f"), "Result"]
    )
    bars = base.mark_bar(size=22, cornerRadiusEnd=4).encode(
        color=alt.Color(
            "Result:N",
            scale=alt.Scale(domain=names, range=[colour["series"][0], colour["series"][1]]),
            legend=alt.Legend(title=None, orient="top"),
        )
    )
    above = base.transform_filter("datum.Gap > 0").mark_text(dy=-8, color=colour["ink"])
    below = base.transform_filter("datum.Gap <= 0").mark_text(dy=10, color=colour["ink"])
    zero = alt.Chart().mark_rule(color=colour["muted"]).encode(y=alt.datum(0))
    return _finish(bars + zero + above.encode(text="Text") + below.encode(text="Text"), colour, 240)


def tradingview(symbol: str, timezone: str, dark: bool, height: int) -> str:
    """TradingView's free Advanced Chart, embedded as they publish it, attribution included."""
    options = {
        "autosize": True,
        "symbol": symbol.replace("-", "."),  # BRK-B is BRK.B at TradingView
        "interval": "D",
        "timezone": timezone,
        "theme": "dark" if dark else "light",
        "style": "1",
        "locale": "en",
        "allow_symbol_change": False,
    }
    return f"""<!DOCTYPE html>
<html><body style="margin:0;height:{height}px">
<div class="tradingview-widget-container" style="height:100%;width:100%">
  <div class="tradingview-widget-container__widget" style="height:calc(100% - 32px);width:100%"></div>
  <div class="tradingview-widget-copyright"><a href="https://www.tradingview.com/"
    rel="noopener nofollow" target="_blank"><span class="blue-text">Track all markets on
    TradingView</span></a></div>
  <script type="text/javascript"
    src="https://s3.tradingview.com/external-embedding/embed-widget-advanced-chart.js" async>
  {json.dumps(options)}
  </script>
</div>
</body></html>"""
