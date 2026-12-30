"""Page 3: did higher scores lead to better returns?"""

from __future__ import annotations

import streamlit as st

from luck_or_skill.render.markdown import PARTIAL_NOTE, badges, card_table, when
from luck_or_skill.report_card.card import (
    EVERYTHING,
    LIVE,
    LIVE_SCORES,
    PARTIAL,
    PARTIAL_SCORES,
    ReportCard,
)
from luck_or_skill.report_card.results import (
    ALL,
    ENOUGH,
    HORIZONS,
    MIN_SAMPLES,
    Result,
    Verdict,
    verdict,
)
from luck_or_skill.scoring.overall import LEAN_DOWN, LEAN_UP
from luck_or_skill.ui import charts
from luck_or_skill.ui.common import header, load_report_card, safe, settings, watchlist
from luck_or_skill.ui.parts import Tile, is_dark, show_tiles
from luck_or_skill.ui.parts import card as panel

KIND_NAMES = {LIVE: "Live scores", PARTIAL: "Past-price test"}


def page() -> None:
    header(
        "Report card",
        "Did higher scores lead to better returns? This page checks, using past scores and the "
        "prices that followed. Past results don't predict future ones.",
        "fact_check",
        "teal",
    )
    with st.spinner("Matching scores with later prices…"):
        card = load_report_card()

    _verdict(card)
    st.subheader("Look closer", icon=":material/search:")
    kind_place, score_place, ticker_place = st.columns(3)
    kinds = [LIVE, PARTIAL]
    kind = kind_place.selectbox(
        "Scores", kinds, index=0 if _live_is_ready(card) else 1, format_func=KIND_NAMES.get
    )
    score = score_place.selectbox("Part", LIVE_SCORES if kind == LIVE else PARTIAL_SCORES)
    tickers = [EVERYTHING, *watchlist().symbols()]
    ticker = ticker_place.selectbox(
        "Ticker", tickers, help="SPY is the yardstick, so it is only shown on its own."
    )

    if kind == PARTIAL:
        st.markdown(f":orange-badge[PARTIAL BACKFILL] {PARTIAL_NOTE}")
    _coverage(card, kind, ticker)
    results = card.results(kind, score, ticker)
    if results:
        with panel("results"):
            _in_words(results)
            _charts(results)
            with st.expander("All the numbers", icon=":material/table_rows:"):
                st.markdown(safe("\n".join(card_table(results))))
    with st.expander("How to read this", icon=":material/help:"):
        _notes(card)


def _live_is_ready(card: ReportCard) -> bool:
    """Live scores open first only once there are enough of them to say something."""
    everything = card.results(LIVE, "Overall", EVERYTHING)
    return any(
        r.bucket == ALL and r.horizon == HORIZONS[1] and r.evidence == ENOUGH for r in everything
    )


def _verdict(card: ReportCard) -> None:
    """The answer first: do high scores beat low ones, and could it be luck?"""
    samples = card.chosen(PARTIAL, EVERYTHING)
    result = None if samples.empty else verdict(samples, samples["partial"], HORIZONS[1])
    if result is None:
        return
    with panel("verdict"):
        st.subheader(_verdict_title(result), icon=":material/gavel:")
        least, most = result.likely
        st.markdown(
            f"After a high score, stocks did **{abs(result.gap):.1f} points "
            f"{'better' if result.gap > 0 else 'worse'}** than after a low one, over the next "
            f"{result.horizon} trading days. There is a lot of luck in returns, so the true gap could be anywhere from "
            f"**{least:+.1f} to {most:+.1f}**"
            + (
                ", which is all above zero."
                if result.proven
                else ". Zero is inside that range, so there may be no real difference."
            )
        )
        tiles = [
            Tile(f"High scores, {LEAN_UP:g} or more", f"{result.high:+.1f}%",
                 meaning="Average return against SPY"),
            Tile(f"Low scores, {LEAN_DOWN:g} or less", f"{result.low:+.1f}%",
                 meaning="Average return against SPY"),
        ]  # fmt: skip
        if result.years:
            tiles.append(
                Tile("Years high scores won", f"{result.years_won} of {len(result.years)}",
                     meaning="A coin would win about half")
            )  # fmt: skip
        show_tiles("verdict", tiles)
        if len(result.years) > 1:
            st.markdown("**The gap in each year**")
            st.altair_chart(
                charts.years_chart(result.years, is_dark()),
                alt="High scores minus low scores by year: "
                + ", ".join(f"{year} {gap:+.1f}" for year, gap in result.years.items()),
            )
        if result.low > 0:
            st.markdown(
                "**Why did even low scores beat SPY?** Most likely because these stocks were "
                "picked knowing how they had done. That flatters any method you test on them."
            )
        st.caption(
            f"{result.days:,} scored days, {samples['session'].min():%b %Y} to "
            f"{samples['session'].max():%b %Y}, {samples['symbol'].nunique()} stocks. Trend and "
            "volume only: past news and options aren't available for free, so the full score is "
            "still untested."
        )


def _verdict_title(result: Verdict) -> str:
    if result.proven:
        return "High scores did better than low ones"
    return "The score hasn't been shown to work"


def _in_words(results: list[Result]) -> None:
    """The middle horizon in one sentence, with no claim the evidence can't carry."""
    wanted = {r.bucket: r for r in results if r.horizon == HORIZONS[1] and r.average is not None}
    strong, weak = (next((r for b, r in wanted.items() if b.startswith(w)), None)
                    for w in ("Strong", "Weak"))  # fmt: skip
    if strong is None or weak is None or None in (strong.margin, weak.margin):
        return
    gap = charts.compared(strong) - charts.compared(weak)
    apart = abs(gap) > strong.margin + weak.margin
    side = "better" if gap > 0 else "worse"
    sure = (
        "more than the margin of error"
        if apart
        else "within the margin of error, so it could be chance"
    )
    st.markdown(
        f"**In short:** {HORIZONS[1]} trading days later, strong setups had done "
        f"{abs(gap):.1f} points {side} than weak ones. That is {sure}."
    )


def _coverage(card: ReportCard, kind: str, ticker: str) -> None:
    samples = card.chosen(kind, ticker)
    if kind == PARTIAL:
        st.caption("To add new days, run this in the project folder: luck-or-skill backfill")
    if samples.empty:
        st.info("No saved scores here yet.")
        return
    waiting = int(samples["return_5"].isna().sum())
    text = (
        f"{len(samples):,} saved scores from {samples['session'].min():%d %b %Y} to "
        f"{samples['session'].max():%d %b %Y}. {waiting} of them are still waiting for "
        f"their first result, {HORIZONS[0]} trading days later."
    )
    if kind == LIVE and card.late:
        text += f" {card.late} late scores are left out, because they could know the next day."
    st.caption(text)


def _charts(results: list[Result]) -> None:
    shown = [r for r in results if r.average is not None]
    if not shown:
        st.info(f"Not enough data for a chart: each bucket needs at least {MIN_SAMPLES} results.")
        return
    against = any(r.against_spy is not None for r in shown)
    st.subheader("Average return against SPY" if against else "Average return")
    limits = charts.bucket_limits(shown)
    for column, n in zip(st.columns(len(HORIZONS)), HORIZONS, strict=True):
        column.markdown(f"**{n} trading days later**")
        chart = charts.bucket_chart([r for r in results if r.horizon == n], limits, is_dark())
        column.altair_chart(chart, alt=f"Average return by score bucket after {n} trading days")
    st.caption(
        "Thin lines show a rough margin of error. If it crosses zero, the result could be chance."
    )


def _notes(card: ReportCard) -> None:
    buckets = settings().config.scoring.buckets
    st.markdown(
        safe(
            f"""- Strong is {buckets.strong_min:g} or more, weak is {buckets.weak_max:g} or less. The three \
labels between them split at {LEAN_UP:g} and {LEAN_DOWN:g}.
- Returns run from the next day's open to the close 5, 20 or 60 trading days later, with dividends.
- Compare each bucket with "{ALL}", not just with zero. You picked these tickers knowing how they \
had done, which makes every bucket look better than it was.
- A bucket can look good just because one strong ticker is in it more often. Check the tickers \
one at a time too.
- Neighbouring days share most of the same price move. "Separate periods" counts only days whose \
returns don't overlap. Tickers also move together, so the real evidence is thinner still.
- Fewer than {MIN_SAMPLES} scored days shows as "Not enough data".
- D05.SI is in Singapore dollars and SPY in US dollars, so their gap includes currency moves."""
        )
    )
    lines = [
        f"- {symbol}: {bars.source}, as of {when(bars.as_of, settings().zone)}{badges(bars)}"
        for symbol, bars in card.bars.items()
    ]
    lines += [f"- {gap.symbol}: **MISSING** {gap.reason}" for gap in card.missing]
    st.markdown(safe("**Daily bars**\n" + "\n".join(lines)))
