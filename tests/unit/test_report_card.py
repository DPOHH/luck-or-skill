"""Past scores matched with later returns. Above all: no score may see the future."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, timedelta

import numpy as np
import pandas as pd
import pytest
from conftest import FakeVendor, Time, make_bars

from luck_or_skill.config import Buckets, Weights
from luck_or_skill.data.market import MarketData
from luck_or_skill.indicators.trend import trend
from luck_or_skill.indicators.volume import volume_metrics
from luck_or_skill.models import Bar
from luck_or_skill.pipeline import Analyst
from luck_or_skill.render.markdown import report_card_text
from luck_or_skill.report_card.backfill import BackfillStore, backfill, score_days
from luck_or_skill.report_card.card import EVERYTHING, LIVE, PARTIAL, build
from luck_or_skill.report_card.results import (
    ALL,
    ENOUGH,
    FEW,
    NOT_ENOUGH,
    later_returns,
    partial_score,
    separate_periods,
    summarise,
    verdict,
)
from luck_or_skill.scoring import factors as rules
from luck_or_skill.scoring.overall import MIXED, NEGATIVE, POSITIVE, STRONG, WEAK
from luck_or_skill.storage.scores import DailyScore, ScoreHistory

END = datetime(2026, 12, 17, 5, tzinfo=UTC)


def wavy(n=420, seed=1):
    moves = np.random.default_rng(seed).normal(0.0005, 0.015, n)
    return list(100 * np.exp(np.cumsum(moves)))


def frame_of(closes, **changes):
    return make_bars(closes, end=END, **changes).df()


def threads():
    return ThreadPoolExecutor(2)


# Scoring past days -----------------------------------------------------------------


def test_a_past_score_ignores_everything_after_that_day():
    frame = frame_of(wavy())
    changed = frame.copy()
    changed.iloc[301:] *= 7
    assert score_days(frame, [300]) == score_days(changed, [300])


def test_a_past_score_is_what_the_live_rules_would_have_given():
    frame = frame_of(wavy())
    known = frame.iloc[:301]
    ((day, technical, volume),) = score_days(frame, [300])
    assert day == frame.index[300].date()
    assert technical == rules.technical(trend(known), 5).score
    assert volume == rules.volume_pressure(volume_metrics(known), 5).score


def test_backfill_agrees_with_a_live_run_on_the_same_day(settings, database):
    bars = make_bars(wavy(), end=END)
    time = Time(END + timedelta(hours=20))
    vendors = {"yfinance": FakeVendor("yfinance", time, history=bars)}
    vendors["finnhub"] = FakeVendor("finnhub", time)
    market = MarketData(settings, database, vendors, now=time)
    live = {
        f.key: f.score
        for f in Analyst(settings, market, database, now=time).analyse("NVDA").factors
    }
    ((_, technical, volume),) = score_days(bars.df(), [len(bars.bars) - 1])
    assert (technical, volume) == (live["technical"], live["volume_pressure"])


def test_backfill_can_be_repeated_and_only_adds_new_days(database):
    store, closes = BackfillStore(database), wavy(260)
    old = {"NVDA": frame_of(closes).iloc[:-3]}
    assert backfill(old, store, 10, pool=threads) == 257 - 199
    assert backfill(old, store, 10, pool=threads) == 0
    seen = []
    new = {"NVDA": frame_of(closes)}
    assert backfill(new, store, 10, lambda *p: seen.append(p), pool=threads) == 3
    assert seen[-1] == (3, 3)
    saved = store.load(["NVDA"])
    assert len(saved) == saved["session"].nunique() == 61


def test_backfill_goes_back_only_as_far_as_asked(database):
    store = BackfillStore(database)
    backfill({"NVDA": frame_of(wavy(700))}, store, 1, pool=threads)
    assert min(store.sessions("NVDA")) >= END.date() - timedelta(days=366)


def test_days_without_volume_are_not_given_a_made_up_score(database):
    store = BackfillStore(database)
    frame = frame_of(wavy(230))
    frame["volume"] = 0.0
    backfill({"NVDA": frame}, store, 10, pool=threads)
    assert store.sessions("NVDA")
    assert store.load(["NVDA"]).empty


def test_too_short_a_history_is_skipped(database):
    short = {"A": frame_of(wavy(150)), "B": pd.DataFrame()}
    assert backfill(short, BackfillStore(database), 10, pool=threads) == 0


# Later returns ---------------------------------------------------------------------


def priced(rows, zone="America/New_York"):
    """Bars from (day, open, close, adjusted close)."""
    bars = [
        Bar(
            t=datetime.combine(day, datetime.min.time(), UTC) + timedelta(hours=15),
            open=o, high=max(o, c), low=min(o, c), close=c, adj_close=a, volume=1,
        )
        for day, o, c, a in rows
    ]  # fmt: skip
    return make_bars([1.0], bars=bars, timezone=zone).df()


def days(n, start=date(2026, 1, 5)):
    return [start + timedelta(days=i) for i in range(n)]


def test_return_runs_from_the_next_open_to_the_fifth_close():
    rows = [(d, 100 + i, 200 + i, 200 + i) for i, d in enumerate(days(7))]
    result = later_returns(priced(rows), None)
    assert result["return_5"].iloc[0] == pytest.approx((205 / 101 - 1) * 100)
    assert result["return_5"].iloc[1] == pytest.approx((206 / 102 - 1) * 100)
    assert result["return_5"].iloc[2:].isna().all()  # five days haven't passed yet


def test_dividends_count_towards_the_return():
    # A 10% dividend after the first day, with no other movement.
    rows = [(d, 100, 100 if i < 2 else 90, 90) for i, d in enumerate(days(6))]
    rows = [(d, 100 if i < 2 else 90, c, a) for i, (d, _, c, a) in enumerate(rows)]
    assert later_returns(priced(rows), None)["return_5"].iloc[0] == pytest.approx(0)


def test_comparison_uses_the_same_dates_despite_different_holidays():
    ours = priced([(d, 10, 10, 10) for d in days(7)])
    # SPY is shut on the second day, so its return starts from the third day's open.
    spy = [(d, 100 + i, 100 + i, 100 + i) for i, d in enumerate(days(7)) if i != 1]
    result = later_returns(ours, priced(spy))
    assert result["vs_5"].iloc[0] == pytest.approx(-(105 / 102 - 1) * 100)


def test_no_comparison_until_spy_has_caught_up():
    ours = priced([(d, 10, 10, 10) for d in days(7)])
    result = later_returns(ours, priced([(d, 10, 10, 10) for d in days(5)]))
    assert result["return_5"].notna().iloc[0]
    assert np.isnan(result["vs_5"].iloc[0])


def test_a_stock_against_itself_is_level():
    frame = frame_of(wavy(100))
    assert later_returns(frame, frame)["vs_20"].dropna().abs().max() < 1e-9


def test_a_zero_open_is_never_used():
    rows = [(d, 0 if i == 1 else 10, 10, 10) for i, d in enumerate(days(7))]
    assert np.isnan(later_returns(priced(rows), None)["return_5"].iloc[0])


# Buckets ---------------------------------------------------------------------------


def samples(n, symbol="NVDA", value=1.0, start=0):
    return pd.DataFrame(
        {
            "symbol": symbol,
            "position": range(start, start + n),
            "return_5": value + 2,
            "vs_5": [value + (0.5 if i % 2 else -0.5) for i in range(n)],
        }
    )


def test_buckets_use_the_configured_limits_and_one_decimal():
    s = samples(4)
    score = pd.Series([7.96, 7.94, 3.04, 3.06])
    counts = {r.bucket: r.days for r in summarise(s, score, Buckets(), 5)}
    assert counts == {STRONG: 1, POSITIVE: 1, MIXED: 0, NEGATIVE: 1, WEAK: 1, ALL: 4}


def test_figures_stay_hidden_below_thirty_days():
    few = summarise(samples(29), pd.Series([9.0] * 29), Buckets(), 5)[0]
    assert (few.evidence, few.average, few.against_spy) == (NOT_ENOUGH, None, None)
    enough = summarise(samples(30), pd.Series([9.0] * 30), Buckets(), 5)[0]
    assert enough.average == pytest.approx(3)
    assert enough.against_spy == pytest.approx(1)
    assert enough.beat_spy == 100
    assert (enough.periods, enough.evidence) == (6, FEW)


def test_margin_uses_separate_periods_not_days():
    s = samples(150)
    r = summarise(s, pd.Series([9.0] * 150), Buckets(), 5)[0]
    assert (r.periods, r.evidence) == (30, ENOUGH)
    assert r.margin == pytest.approx(1.96 * s["vs_5"].std() / 30**0.5)


def test_separate_periods_do_not_overlap():
    part = pd.DataFrame({"symbol": ["A"] * 5 + ["B"], "position": [0, 4, 5, 9, 10, 3]})
    assert separate_periods(part, 5) == 4  # A on days 0, 5 and 10, and B once


def test_partial_score_ignores_options_and_news():
    both = pd.DataFrame({"technical": [10.0], "volume_pressure": [8.0]})
    assert partial_score(both, Weights())[0] == 9
    assert partial_score(both, Weights(technical=3))[0] == 9.5
    assert partial_score(both, Weights(technical=0, volume_pressure=0))[0] == 9


# The whole card --------------------------------------------------------------------


@pytest.fixture
def card(settings, database):
    def run(history=None):
        time = Time(END + timedelta(hours=20))
        answers = {"history": history} if history else {}
        vendors = {"yfinance": FakeVendor("yfinance", time, **answers)}
        return build(settings, database, MarketData(settings, database, vendors, now=time))

    return run


def save(settings, database, session, as_of, missing="", symbol="NVDA"):
    score = DailyScore(symbol, session, as_of, 9, 8, 9, 9, 5, 5, None, "Low", missing)
    ScoreHistory(database, settings.config).save(score)


def test_live_and_backfilled_scores_are_never_mixed(settings, database, card):
    bars = make_bars(wavy(300), end=END)
    backfill({"NVDA": bars.df()}, BackfillStore(database), 10, pool=threads)
    save(settings, database, date(2026, 12, 1), datetime(2026, 12, 2, 1, tzinfo=UTC))
    result = card(bars)
    assert len(result.samples[LIVE]) == 1
    assert len(result.samples[PARTIAL]) == 101
    assert result.results(LIVE, "Overall", EVERYTHING)[0].days == 1
    assert "Partial backfill" in report_card_text(result)


def test_late_scores_are_left_out(settings, database, card):
    save(settings, database, date(2026, 12, 1), datetime(2026, 12, 2, 20, tzinfo=UTC))
    result = card(make_bars(wavy(300), end=END))
    assert result.samples[LIVE].empty
    assert result.late == 1


def test_a_missing_factor_is_not_tested_as_a_five(settings, database, card):
    when = datetime(2026, 12, 2, 1, tzinfo=UTC)
    save(settings, database, date(2026, 12, 1), when, missing="options,news")
    result = card(make_bars(wavy(300), end=END))
    news, technical = (result.results(LIVE, s, EVERYTHING)[5] for s in ("News", "Technical"))
    assert (technical.horizon, technical.bucket) == (5, ALL)
    assert (news.days, technical.days) == (0, 1)


def test_spy_is_only_shown_on_its_own(settings, database, card):
    bars = make_bars(wavy(300), end=END)
    backfill({"SPY": bars.df()}, BackfillStore(database), 10, pool=threads)
    result = card(bars)
    assert result.results(PARTIAL, "Technical", EVERYTHING) == []
    alone = result.results(PARTIAL, "Technical", "SPY")[5]
    assert alone.bucket == ALL
    assert alone.average is not None
    assert alone.against_spy is None


def test_no_data_at_all(card):
    result = card()
    assert result.missing
    assert result.results(LIVE, "Overall", EVERYTHING) == []
    assert "No scores" in report_card_text(result)


# Do high scores beat low ones? -----------------------------------------------------


def halves(after, n=1000):
    """Half the days score 8 and half score 3, with returns made by `after(high, rng)`."""
    rng = np.random.default_rng(4)
    high = np.arange(n) % 2 == 0
    rows = pd.DataFrame(
        {
            "session": [date(2022, 1, 1) + timedelta(days=i) for i in range(n)],
            "vs_20": after(high, rng),
        }
    )
    return rows, pd.Series(np.where(high, 8.0, 3.0))


def test_verdict_finds_a_real_difference():
    result = verdict(*halves(lambda high, rng: high * 2.0 + rng.normal(0, 1, len(high))), 20)
    assert result.gap == pytest.approx(2, abs=0.2)
    assert result.proven
    assert result.likely[0] < result.gap < result.likely[1]
    assert result.years_won == len(result.years) == 3


def test_verdict_does_not_call_noise_proof():
    result = verdict(*halves(lambda high, rng: rng.normal(0, 5, len(high))), 20)
    assert not result.proven
    assert result.likely[0] < 0 < result.likely[1]


def test_verdict_needs_enough_of_both():
    rows, score = halves(lambda high, rng: high * 1.0, n=40)
    assert verdict(rows, score, 20) is None
    assert verdict(pd.DataFrame(), pd.Series(dtype=float), 20) is None
