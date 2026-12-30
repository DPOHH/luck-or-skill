"""The scoring rules, checked against the tables in SCORING.md."""

from datetime import UTC, date, datetime

import numpy as np
import pytest

from luck_or_skill.config import ScoringConfig
from luck_or_skill.indicators.options import OptionMetrics
from luck_or_skill.indicators.volume import VolumeMetrics
from luck_or_skill.scoring import factors as rules
from luck_or_skill.scoring.model import Factor, Signal, build_factor, to_score
from luck_or_skill.scoring.overall import cases, combine, what_would_change
from luck_or_skill.scoring.risk import assess_risk
from luck_or_skill.storage.iv_history import IvHistory

CONFIG = ScoringConfig()
CALM = assess_risk(1.0, 0.8, 10, 60)


def factor(x, key="technical", title="Technical"):
    return Factor(key, title, to_score(x), [Signal(title, x, f"{title} reading")])


def four(technical, volume, options, news):
    keys = (
        ("technical", "Technical"),
        ("volume_pressure", "Volume & Pressure"),
        ("options", "Options"),
        ("news", "News"),
    )
    xs = (technical, volume, options, news)
    return [factor(x, *k) for x, k in zip(xs, keys, strict=True)]


@pytest.mark.parametrize(
    ("x", "score"),
    [(-1, 1), (-0.5, 3), (-0.1, 4.6), (0, 5), (0.1, 5.5), (0.5, 7.5), (1, 10), (3, 10)],
)
def test_signal_to_score(x, score):
    assert to_score(x) == pytest.approx(score)


@pytest.mark.parametrize(
    ("bands", "expected"),
    [
        (
            rules.UP_DOWN,
            {1.5: 1, 1.49: 0.5, 1.2: 0.5, 1.19: 0, 1 / 1.2: -0.5, 0.84: 0, 1 / 1.5: -1, 0.68: -0.5},
        ),
        (
            rules.CMF,
            {
                0.2: 1,
                0.19: 0.5,
                0.05: 0.5,
                0.049: 0,
                -0.049: 0,
                -0.05: -0.5,
                -0.19: -0.5,
                -0.2: -1,
            },
        ),
        (rules.AD_SLOPE, {0.051: 1, 0.05: 0, -0.05: 0, -0.051: -1}),
        (rules.MFI, {81: 0, 80: 1, 56: 1, 55: 0, 45: 0, 44.9: -1, 20: -1, 19.9: 0}),
        (
            rules.PUT_CALL["stock"],
            {0.49: 1, 0.5: 0.5, 0.69: 0.5, 0.7: 0, 1.0: 0, 1.01: -0.5, 1.3: -0.5, 1.31: -1},
        ),
        (
            rules.PUT_CALL["index"],
            {0.89: 1, 0.9: 0.5, 1.2: 0, 1.8: 0, 1.81: -0.5, 2.2: -0.5, 2.21: -1},
        ),
        (
            rules.SKEW["stock"],
            {-0.01: 1, 0: 0.5, 0.05: 0, 0.2: 0, 0.21: -0.5, 0.3: -0.5, 0.31: -1},
        ),
        (
            rules.SKEW["index"],
            {0.14: 1, 0.15: 0.5, 0.25: 0, 0.45: 0, 0.46: -0.5, 0.55: -0.5, 0.56: -1},
        ),
        (rules.UNUSUAL, {0.31: 0.5, 0.3: 0, -0.3: 0, -0.31: -0.5}),
    ],
)
def test_bands_match_scoring_md(bands, expected):
    assert {value: bands.signal(value) for value in expected} == expected


# Factors --------------------------------------------------------------------------


def volume(**changes):
    quiet = {
        "volume": 100.0,
        "rvol_20": 1.0,
        "rvol_50": 1.0,
        "day_change_pct": 1.0,
        "obv_above_average": True,
        "obv_average_rising": False,
        "up_down_ratio": 1.0,
        "cmf": 0.0,
        "ad_slope": 0.0,
        "mfi": 50.0,
    }
    return VolumeMetrics(**(quiet | changes))


@pytest.mark.parametrize(
    ("rvol", "change", "signal"),
    [
        (1.49, 2, 0),
        (1.5, 2, 1),
        (3.0, 2, 1),
        (3.01, 2, 0.5),
        (2.0, -2, -1),
        (4.0, -2, -0.5),
        (2.0, 0.2, 1),
        (2.0, 0.19, 0),
        (2.0, -0.2, -1),
    ],
)
def test_relative_volume_rule(rvol, change, signal):
    result = rules.volume_pressure(volume(rvol_20=rvol, day_change_pct=change), 5)
    assert next(s.value for s in result.signals if s.name == "Relative volume") == signal


def test_quiet_volume_is_exactly_neutral():
    result = rules.volume_pressure(volume(), 5)
    assert result.score == 5
    assert result.drivers == []


def test_volume_factor_needs_four_checks():
    three = volume(rvol_20=None, cmf=None, mfi=None)
    assert "only 3 of the 4" in rules.volume_pressure(three, 5).missing
    assert rules.volume_pressure(volume(rvol_20=None, cmf=None), 5).missing is None


def option_stats(**changes):
    base = {
        "session": date(2026, 12, 17),
        "traded": 5000,
        "put_call_volume": 0.4,
        "put_call_interest": 0.8,
        "iv_30": 0.4,
        "skew": 0.1,
        "skew_expiry": date(2027, 1, 15),
        "max_pain": 100.0,
        "max_pain_expiry": date(2027, 1, 15),
        "unusual_balance": 0.0,
    }
    return OptionMetrics(**(base | changes))


def test_options_factor_by_hand():
    # Signals 1, 0, 0, 0 average 0.25, which is 6.25.
    assert rules.options(option_stats(), False, 1000, 5).score == 6.25


def test_index_funds_use_their_own_bands():
    stats = option_stats(put_call_volume=1.5, put_call_interest=1.5, skew=0.35)
    assert rules.options(stats, True, 1000, 5).score == 5
    assert rules.options(stats, False, 1000, 5).score < 3


def test_thin_options_trading_is_missing():
    result = rules.options(option_stats(traded=999), False, 1000, 5)
    assert "999 contracts" in result.missing
    assert result.score == 5


def test_drivers_are_the_biggest_signals_first():
    signals = [Signal("a", 0.5, "small"), Signal("b", -1, "big"), Signal("c", 0, "none")]
    assert build_factor("k", "t", signals, 1, 5).drivers == ["big", "small"]


# Overall --------------------------------------------------------------------------


def test_worked_example_in_scoring_md():
    factors = four(0.40, 0.50, -0.25, 0.28)
    risk = assess_risk(3.4, 1.8, 35, 40)
    overall = combine(factors, risk, 40, CONFIG)
    assert [round(f.score, 1) for f in factors] == [7.0, 7.5, 4.0, 6.4]
    assert (overall.score, overall.label) == (6.2, "Leaning positive")
    assert (risk.points, risk.score, risk.level) == (6, 5.5, "Medium")
    assert overall.confidence == "Medium"


@pytest.mark.parametrize(
    ("x", "score", "label"),
    [
        (0.6, 8.0, "Strong setup"),
        (0.58, 7.9, "Leaning positive"),
        (0.2, 6.0, "Leaning positive"),
        (0.18, 5.9, "Mixed"),
        (-0.22, 4.1, "Mixed"),
        (-0.25, 4.0, "Leaning negative"),
        (-0.5, 3.0, "Weak setup"),
        (-0.47, 3.1, "Leaning negative"),
    ],
)
def test_buckets(x, score, label):
    overall = combine(four(x, x, x, x), CALM, 60, CONFIG)
    assert (overall.score, overall.label) == (score, label)


def test_weights_change_the_score():
    config = ScoringConfig.model_validate({"weights": {"technical": 3}})
    assert combine(four(1, 0, 0, 0), CALM, 60, config).score == 7.5  # (30 + 15) / 6


def test_risk_leaves_the_score_alone_unless_weighted():
    wild = assess_risk(9, 3, 70, 3)
    factors = four(0.4, 0.4, 0.4, 0.4)
    assert combine(factors, wild, 3, CONFIG).score == combine(factors, CALM, 60, CONFIG).score
    weighted = ScoringConfig.model_validate({"risk": {"mode": "weighted"}})
    assert combine(factors, wild, 3, weighted).score == 5.8  # (4 × 7 + 1) / 5


def missing(count):
    result = four(0, 0, 0, 0)
    for i in range(count):
        result[i] = Factor(result[i].key, result[i].title, 5, missing="gone")
    return result


@pytest.mark.parametrize(
    ("risk", "gone", "days", "confidence"),
    [
        (CALM, 0, 60, "High"),
        (CALM, 1, 60, "Medium"),
        (CALM, 2, 60, "Low"),
        (CALM, 0, 7, "Low"),
        (CALM, 0, 8, "High"),
        (assess_risk(9, 3, 70, 60), 0, 60, "Low"),
        (assess_risk(None, None, None, None), 0, None, "Low"),
    ],
)
def test_confidence_limits(risk, gone, days, confidence):
    assert combine(missing(gone), risk, days, CONFIG).confidence == confidence


def test_risk_bands():
    def points(**reading):
        inputs = {"atr_pct": None, "beta": None, "drawdown_pct": None, "earnings_days": None}
        checks = assess_risk(**(inputs | reading)).checks
        return next(c.points for c in checks if c.points is not None)

    assert [points(atr_pct=x) for x in (1.49, 1.5, 3, 5, 5.1)] == [0, 1, 2, 2, 3]
    assert [points(beta=x) for x in (-1, 1, 1.5, 2, 2.1)] == [0, 0, 1, 2, 3]
    assert [points(drawdown_pct=x) for x in (14.9, 15, 30, 50, 50.1)] == [0, 1, 2, 2, 3]
    assert [points(earnings_days=x) for x in (31, 30, 15, 14, 8, 7, 0)] == [0, 1, 1, 2, 2, 3, 3]


def test_missing_risk_check_is_scaled_not_assumed_calm():
    risk = assess_risk(4, 1.8, 40, None)  # 2 + 2 + 2 of a possible 9
    assert risk.points == 8
    assert risk.level == "High"


def test_etf_without_earnings_is_not_missing():
    assert assess_risk(1, 1, 10, None, no_earnings=True).points == 0


def test_cases_rank_by_effect_and_skip_missing_factors():
    factors = four(0.2, 0.9, -0.5, 1)
    factors[3] = Factor("news", "News", 5, factors[3].signals, missing="gone")
    bull, bear = cases(factors, CONFIG)
    assert bull == ["Volume & Pressure reading", "Technical reading"]
    assert bear == ["Options reading"]


def test_what_would_change_names_the_nearest_threshold():
    result = rules.volume_pressure(volume(cmf=0.04), 5)
    assert what_would_change([result])[0] == (
        "CMF(20) is +0.040; above +0.050 would lift the score"
    )


# IV history -----------------------------------------------------------------------


def save(history, values):
    days = np.arange("2026-01-01", "2026-12-31", dtype="datetime64[D]")[: len(values)]
    for day, value in zip(days.tolist(), values, strict=True):
        history.save("T", day, value, datetime(day.year, day.month, day.day, 21, tzinfo=UTC))


def test_iv_rank_waits_for_enough_days(database):
    history = IvHistory(database)
    save(history, [0.3] * 28)
    today = date(2026, 12, 17)
    early = history.rank("T", today, 0.4, needed=30)
    assert early.collecting
    assert (early.days, early.rank) == (29, None)


def test_iv_rank_by_hand(database):
    history = IvHistory(database)
    save(history, [0.2] * 10 + [0.3] * 20 + [0.6] * 10)
    rank = history.rank("T", date(2026, 12, 17), 0.4, needed=30)
    assert rank.rank == pytest.approx(50)  # halfway from 0.2 to 0.6
    assert rank.percentile == pytest.approx(75)  # 30 of 40 earlier days were lower


def test_iv_keeps_one_value_per_session_the_latest(database):
    history = IvHistory(database)
    day = date(2026, 12, 17)
    late, early = (datetime(2026, 12, 17, h, tzinfo=UTC) for h in (21, 16))
    history.save("T", day, 0.5, late)
    history.save("T", day, 0.9, early)  # an older reading must not overwrite it
    with database.connect() as db:
        assert db.execute("SELECT iv FROM iv_history").fetchall() == [(0.5,)]
