"""The What if method: similar past periods, and the words around them."""

import numpy as np
import pandas as pd
import pytest

from luck_or_skill.whatif.model import (
    COUNT,
    LEVERS,
    THIRD,
    current,
    for_ticker,
    month_end,
    moved,
    official_history,
    similar,
)
from luck_or_skill.whatif.stories import PLACES, PRESETS, STORIES, story, where

MONTHS = pd.period_range("1962-01", periods=700, freq="M")


def made_up(falls_when_rising=True):
    """Inflation swings up and down, and the market does the opposite."""
    wave = np.sin(np.arange(len(MONTHS)) / 11)
    history = pd.DataFrame({key: 4 + wave for key in LEVERS}, index=MONTHS)
    side = -1 if falls_when_rising else 1
    market = pd.Series(np.exp(side * wave * 0.2) * 100, index=MONTHS)
    return history, market


def test_it_finds_what_really_followed():
    history, market = made_up()
    up = similar({"cpi": (4.0, 4.9)}, 6, history, market)
    down = similar({"cpi": (4.0, 3.1)}, 6, history, market)
    assert up.bull < 0 < down.bear
    assert up.up == 0
    assert down.up == COUNT


def test_periods_never_overlap():
    history, market = made_up()
    found = similar({"cpi": (4.0, 3.5)}, 12, history, market)
    starts = sorted(e.first.ordinal for e in found.episodes)
    assert len(starts) == COUNT
    assert min(np.diff(starts)) >= 12


def test_cases_are_in_order_and_made_of_thirds():
    history, market = made_up()
    found = similar({"fed": (4.0, 3.5)}, 3, history, market)
    assert found.bear <= found.middle <= found.bull
    assert len(found.worst) == len(found.best) == THIRD
    assert found.bear == pytest.approx(np.mean([e.market for e in found.worst]))


def test_only_changed_figures_count():
    history, market = made_up()
    alone = similar({"cpi": (4.0, 3.5)}, 6, history, market)
    broken = history.assign(gdp=np.nan)
    assert similar({"cpi": (4.0, 3.5)}, 6, broken, market) == alone
    assert similar({"gdp": (4.0, 3.5)}, 6, broken, market) is None
    assert similar({}, 6, history, market) is None
    assert moved({"cpi": 3.68, "fed": 4.25}, {"cpi": 3.7, "fed": 3.25}) == {"fed": (4.25, 3.25)}


def test_a_move_never_seen_is_flagged():
    history, market = made_up()
    assert similar({"cpi": (4.0, 4.5)}, 6, history, market).unseen == []
    wild = similar({"cpi": (4.0, 12.0)}, 6, history, market)
    assert wild.unseen == ["Inflation (CPI)"]
    assert wild.loose


def test_ticker_cases_follow_beta_and_never_pass_total_loss():
    history, market = made_up()
    found = similar({"cpi": (4.0, 4.9)}, 6, history, market)
    assert for_ticker(found, 2.0)[1] == pytest.approx(2 * found.middle)
    assert for_ticker(found, 50.0)[0] == -100


def test_saved_history_matches_known_figures():
    """Published values: BLS inflation and unemployment, BEA growth."""
    history = official_history()
    assert history.loc["1980-04", "cpi"] == pytest.approx(14.7, abs=0.1)
    assert history.loc["2022-06", "cpi"] == pytest.approx(9.1, abs=0.1)
    assert history.loc["2020-04", "unemployment"] == pytest.approx(14.8)
    assert history.loc["2020-05", "gdp"] == pytest.approx(-28.0, abs=0.5)
    assert history.index.is_monotonic_increasing
    assert history.index.is_unique


def test_month_end_leaves_out_the_running_month():
    days = pd.date_range("2026-10-01", "2026-12-10", freq="D", tz="America/New_York")
    closes = month_end(pd.DataFrame({"close": range(len(days))}, index=days))
    assert list(closes.index.astype(str)) == ["2026-10", "2026-11"]
    assert closes.iloc[0] == 30


def test_every_move_and_level_has_words():
    for key, lever in LEVERS.items():
        for end in (lever.low, lever.high):
            middle = (lever.low + lever.high) / 2
            told = story(key, middle, end)
            assert len(told.people) == 4
            assert told.bull
            assert told.bear
            assert where(key, end)
        assert PLACES[key]
    assert len(STORIES) == 2 * len(LEVERS)


def test_presets_use_real_figures():
    assert all(key in LEVERS for changes in PRESETS.values() for key in changes)


def test_no_story_tells_anyone_to_buy_or_sell():
    for told in STORIES.values():
        text = " ".join([*told.steps, told.bull, told.bear, *told.people.values()]).lower()
        assert "you should" not in text
        assert "buy now" not in text


def test_current_reads_only_what_is_there():
    class Nothing:
        def get(self, _):
            return None

    assert current(Nothing()) == {}
