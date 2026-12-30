from datetime import date

import pandas as pd
import pytest
from conftest import make_bars

from luck_or_skill.data.clean import suspect_ticks
from luck_or_skill.indicators.price import price_position


def frame(closes, **overrides):
    table = pd.DataFrame(
        {
            "open": closes,
            "high": [c * 1.01 for c in closes],
            "low": [c * 0.99 for c in closes],
            "close": closes,
        },
        index=pd.date_range("2007-05-01", periods=len(closes), freq="D", tz="Asia/Singapore"),
        dtype=float,
    )
    for column, changes in overrides.items():
        for position, value in changes.items():
            table.iloc[position, table.columns.get_loc(column)] = value
    return table


def test_the_dbs_bad_tick_is_caught():
    # Yahoo's real D05.SI bar for 25 May 2007: low 0.245 on a day that opened and closed near 21.8.
    low, high = suspect_ticks(frame([21.8] * 21, low={10: 0.245}))
    assert low == [date(2007, 5, 11)]
    assert high == []


def test_a_real_crash_is_kept():
    low, high = suspect_ticks(frame([100.0] * 12 + [45.0] * 12, low={12: 40.0}))
    assert (low, high) == ([], [])


def test_a_real_one_day_surge_is_kept():
    # Like NVDA in March 2000: the high is far above the trend, but so is that day's close.
    low, high = suspect_ticks(
        frame([10.0] * 21, high={10: 15.5}, close={10: 13.5}, open={10: 11.0})
    )
    assert (low, high) == ([], [])


def test_the_newest_bars_are_never_flagged():
    assert suspect_ticks(frame([100.0] * 20, low={19: 1.0})) == ([], [])


def test_position_matches_a_hand_calculation():
    # 400 days: 10 for a month, up to 50, then settling at 30. Highs and lows are close ± 1.
    closes = [10.0] * 30 + [50.0] + [30.0] * 369
    where = price_position(make_bars(closes))
    assert where.all_time_high.price == 51
    assert where.all_time_low.price == 9
    assert where.all_time_high.away_pct(30) == pytest.approx((30 / 51 - 1) * 100)
    assert where.all_time_low.away_pct(30) == pytest.approx((30 / 9 - 1) * 100)
    # The 50 was 369 days before the last bar, so it is outside the 52-week window.
    assert where.year_high.price == 31
    assert where.year_low.price == 29


def test_flagged_ticks_do_not_set_the_low():
    bars = make_bars([20.0] * 30)
    bars.bars[10].low = 0.2
    where = price_position(bars)
    assert where.all_time_low.price == 19
    assert where.ignored_ticks == [bars.df().index[10].date()]


def test_unfinished_day_can_be_left_out():
    bars = make_bars([1.0, 2.0, 3.0], last_bar_complete=False)
    assert len(bars.df()) == 3
    assert list(bars.df(completed_only=True)["close"]) == [1.0, 2.0]
