"""Beat the score: fair rounds, no peeking, and honest counting."""

from datetime import date, timedelta

import numpy as np
import pandas as pd
import pytest

from luck_or_skill.game import (
    AHEAD,
    ALWAYS_UP,
    COIN,
    ROUNDS,
    SCORE,
    SHOWN,
    YOU,
    Round,
    deal,
    long_run,
    playable,
    tally,
)

DAYS = 3000


def closes(seed):
    moves = np.random.default_rng(seed).normal(0.0004, 0.02, DAYS)
    return pd.Series(100 * np.exp(np.cumsum(moves)))


def samples(symbol, scores):
    first = date(2015, 1, 1)
    return pd.DataFrame(
        {
            "symbol": symbol,
            "session": [first + timedelta(days=i) for i in range(DAYS)],
            "position": range(DAYS),
            "partial": scores,
        }
    )


@pytest.fixture
def market():
    prices = {"AAA": closes(1), "BBB": closes(2)}
    scores = np.random.default_rng(3).uniform(1, 10, DAYS)
    rows = pd.concat([samples(s, scores) for s in prices], ignore_index=True)
    return playable(rows, prices), prices


def test_only_clear_scores_with_a_known_result_are_played(market):
    days, _ = market
    assert ((days["score"] >= 6) | (days["score"] <= 4)).all()
    assert days["position"].min() >= SHOWN
    assert days["position"].max() < DAYS - AHEAD


def test_the_result_is_the_price_twenty_days_later(market):
    days, prices = market
    row = days.iloc[100]
    close, at = prices[row["symbol"]], row["position"]
    assert row["change"] == pytest.approx((close[at + AHEAD] / close[at] - 1) * 100)


def test_a_round_splits_the_chart_at_the_question(market):
    days, prices = market
    for r in deal(days, prices, {"AAA": "Alpha"}, seed=5):
        assert len(r.before) == SHOWN + 1 and r.before[-1] == 0
        assert len(r.after) == AHEAD
        match = days[(days["symbol"] == r.symbol) & (days["session"] == r.day)].iloc[0]
        assert r.change == pytest.approx(match["change"])
        assert r.score == match["score"]
        assert r.name == {"AAA": "Alpha", "BBB": "BBB"}[r.symbol]


@pytest.mark.parametrize("seed", range(5))
def test_no_chart_gives_another_round_away(market, seed):
    rounds = deal(*market, {}, seed)
    assert len(rounds) == ROUNDS
    start = date(2015, 1, 1)
    seen = [(r.symbol, (r.day - start).days) for r in rounds]
    for i, (symbol, at) in enumerate(seen):
        for other, there in seen[i + 1 :]:
            assert symbol != other or abs(at - there) > SHOWN + AHEAD


def test_a_seed_always_deals_the_same_game(market):
    assert deal(*market, {}, 7) == deal(*market, {}, 7)
    assert deal(*market, {}, 7) != deal(*market, {}, 8)


def round_(change, score, coin):
    return Round("AAA", "Alpha", date(2020, 1, 1), score, coin, (0.0,), (change,))


def test_tally_counts_each_player():
    rounds = [round_(5, 8, False), round_(-5, 8, False), round_(-5, 2, True), round_(5, 2, True)]
    assert tally(rounds, [True, True, True, True]) == {YOU: 2, SCORE: 2, COIN: 2, ALWAYS_UP: 2}
    # Rounds that aren't answered yet count for nobody.
    assert tally(rounds, [True]) == {YOU: 1, SCORE: 1, COIN: 0, ALWAYS_UP: 1}


def test_long_run_figures():
    days = pd.DataFrame({"score": [8, 8, 2, 2], "change": [1.0, 2.0, 3.0, -1.0]})
    result = long_run(days)
    assert (result.days, result.score_right, result.always_up_right) == (4, 75, 75)
    assert result.rose_after_low == 50


def test_nothing_to_play():
    empty = playable(pd.DataFrame(), {})
    assert deal(empty, {}, {}, 1) == []
    assert long_run(empty) is None
