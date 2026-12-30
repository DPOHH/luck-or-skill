"""Beat the score: ten hidden charts, one guess each."""

from __future__ import annotations

import random

import streamlit as st

from luck_or_skill.game import (
    AHEAD,
    ALWAYS_UP,
    COIN,
    ROUNDS,
    SCORE,
    SHOWN,
    YOU,
    LongRun,
    Round,
    deal,
    long_run,
    playable,
    tally,
)
from luck_or_skill.pipeline import BENCHMARK
from luck_or_skill.report_card.card import PARTIAL, ReportCard
from luck_or_skill.ui import charts
from luck_or_skill.ui.common import header, load_report_card, safe
from luck_or_skill.ui.parts import Tile, card, is_dark, show_tiles

GAME, ANSWERS, AT, LONG_RUN = "game_rounds", "game_answers", "game_at", "game_long_run"


def page() -> None:
    header(
        "Beat the score",
        f"You see about six months of a real stock, with its name hidden. **Was the price higher "
        f"or lower {AHEAD} trading days later?** After {ROUNDS} rounds, see how you did against "
        "this app's own score, a coin flip and always saying up.",
        "sports_esports",
        "violet",
    )
    if GAME not in st.session_state and not _start():
        return
    # The game lives in the session, so a page update in the middle can't change it.
    rounds: list[Round] = st.session_state[GAME]
    answers: list[bool] = st.session_state[ANSWERS]
    at: int = st.session_state[AT]
    if at < len(rounds):
        _round(rounds, answers, at)
    else:
        _finish(rounds, answers, st.session_state[LONG_RUN])
    with st.expander("How the game works", icon=":material/help:"):
        _rules()


def _start() -> bool:
    with st.spinner("Shuffling past charts…"):
        report = load_report_card()
        rounds, overall = _deal(report, random.randrange(2**32))
    if len(rounds) < ROUNDS:
        st.info(
            "There aren't enough past scores to play yet. New stocks are scored in the "
            "background, which takes a few minutes. You can also run this in the project folder: "
            "luck-or-skill backfill"
        )
        return False
    st.session_state.update({GAME: rounds, ANSWERS: [], AT: 0, LONG_RUN: overall})
    return True


def _deal(report: ReportCard, seed: int) -> tuple[list[Round], LongRun | None]:
    # SPY is the yardstick on the Report card, so it stays out here too.
    bars = {s: b for s, b in report.bars.items() if s != BENCHMARK}
    closes = {s: b.df(completed_only=True)["adj_close"] for s, b in bars.items()}
    days = playable(report.samples[PARTIAL], closes)
    return deal(days, closes, {s: b.name for s, b in bars.items()}, seed), long_run(days)


def _again() -> None:
    for key in (GAME, ANSWERS, AT, LONG_RUN):
        st.session_state.pop(key, None)


def _guess(up: bool) -> None:
    # A quick double click must not answer the same round twice.
    if len(st.session_state[ANSWERS]) == st.session_state[AT]:
        st.session_state[ANSWERS] = [*st.session_state[ANSWERS], up]


def _next(at: int) -> None:
    st.session_state[AT] = at + 1


def _round(rounds: list[Round], answers: list[bool], at: int) -> None:
    r, answered = rounds[at], len(answers) > at
    with card("round"):
        right = tally(rounds, answers)[YOU]
        st.progress(len(answers) / ROUNDS, f"Round {at + 1} of {ROUNDS} · {right} right so far")
        st.altair_chart(
            charts.game_chart(r, answered, is_dark()),
            alt="Price of a hidden stock over six months"
            + (f", then {r.change:+.1f}% over the next {AHEAD} trading days" if answered else ""),
        )
        if answered:
            _answer(r, answers[at], at)
        else:
            st.markdown(f"**{AHEAD} trading days later, was the price higher or lower?**")
            with st.container(horizontal=True):
                st.button("Higher", icon=":material/trending_up:", key="game_up",
                          on_click=_guess, args=(True,))  # fmt: skip
                st.button("Lower", icon=":material/trending_down:", key="game_down",
                          on_click=_guess, args=(False,))  # fmt: skip


def _answer(r: Round, said_up: bool, at: int) -> None:
    size = f"{abs(r.change):.1f}%" if abs(r.change) >= 0.05 else "less than 0.1%"
    moved = f"The price {'rose' if r.went_up else 'fell'} {size}."
    if said_up == r.went_up:
        st.success(f"**You got it.** {moved}", icon=":material/check_circle:")
    else:
        st.warning(f"**Not this time.** {moved}", icon=":material/cancel:")
    says = "higher" if r.score_says_up else "lower"
    verdict = "right" if r.score_says_up == r.went_up else "wrong"
    st.markdown(
        f"The score was **{r.score:.1f} of 10**, which leans {says}. It was **{verdict}**. "
        f"The coin was {'right' if r.coin == r.went_up else 'wrong'}."
    )
    if st.session_state.get("game_hide"):
        st.caption("The stock's name stays hidden.")
    else:
        st.caption(safe(f"This was {r.name} ({r.symbol}) on {r.day:%d %b %Y}."))
    last = at + 1 == ROUNDS
    st.button("See the result" if last else "Next round", icon=":material/arrow_forward:",
              icon_position="right", type="primary", key="game_next", on_click=_next,
              args=(at,))  # fmt: skip


def _finish(rounds: list[Round], answers: list[bool], overall: LongRun | None) -> None:
    right = tally(rounds, answers)
    with card("result"):
        st.subheader(_headline(right), icon=":material/emoji_events:")
        st.altair_chart(
            charts.players_chart(right, ROUNDS, is_dark()),
            alt=", ".join(f"{name}: {n} right" for name, n in right.items()),
        )
        st.markdown(
            f"**Don't read much into {ROUNDS} rounds.** About 1 in 6 people would get 7 or more "
            "right just by flipping a coin."
        )
        st.button("Play again", icon=":material/replay:", type="primary", key="game_again",
                  on_click=_again)  # fmt: skip
    if overall:
        with card("long_run"):
            _long_run(overall)


def _headline(right: dict[str, int]) -> str:
    you, score = right[YOU], right[SCORE]
    if you > score:
        result = "You beat the score"
    elif you < score:
        result = "The score beat you"
    else:
        result = "You and the score tied"
    return f"{result}, {you} to {score}"


def _long_run(overall: LongRun) -> None:
    st.subheader(f"The same question on {overall.days:,} past days", icon=":material/history:")
    st.caption("Every past day the game can pick from, instead of only ten.")
    behind = overall.score_right < overall.always_up_right
    show_tiles(
        "long-run",
        [
            Tile(SCORE, f"{overall.score_right:.0f}% right",
                 "Behind always up" if behind else "Ahead of always up",
                 "orange" if behind else "green",
                 "How often its lean matched what the price did."),
            Tile(ALWAYS_UP, f"{overall.always_up_right:.0f}% right",
                 meaning="No chart, no score. Just expecting a rise every time."),
            Tile(COIN, "50% right", meaning="What pure luck gives over many rounds."),
        ],
    )  # fmt: skip
    if overall.rose_after_low is not None:
        st.markdown(
            f"Even after a **low** score, the price was higher {AHEAD} trading days later "
            f"{overall.rose_after_low:.0f}% of the time."
        )
    st.caption(
        "Always up looks good partly because these stocks were picked knowing how they had done. "
        "Stocks that failed aren't here."
    )


def _rules() -> None:
    st.toggle(
        "Keep stock names hidden",
        key="game_hide",
        persist_state="session",
        help="Names and dates stay hidden after each answer too. Useful when you share your "
        "screen or record a video.",
    )
    st.markdown(
        f"""- Each round is a random past day of a stock on your watchlist. SPY is left out.
- The chart covers {SHOWN} trading days and shows the change against the day of the question, not the price. \
Dividends are included.
- The score uses **trend and volume only**, worked out from what was known on that day. Past news \
and options data aren't available for free.
- Only days with a clear score are used: 6 or more leans higher, 4 or less leans lower.
- Two charts of the same stock never overlap in one game.
- No money is involved, not even pretend money. It shows how hard guessing is, and says nothing \
about what to buy.
- Source: yfinance, daily closes."""
    )
