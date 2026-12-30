"""Saved daily scores: which one is kept, and what counts as 'yesterday'."""

from datetime import UTC, date, datetime

import pytest

from luck_or_skill.storage.scores import DailyScore, ScoreHistory, next_open

THURSDAY, FRIDAY = date(2026, 12, 17), date(2026, 12, 18)
EVENING = datetime(2026, 12, 18, 1, tzinfo=UTC)  # Thursday 20:00 in New York


def score(overall, session=THURSDAY, as_of=EVENING, symbol="NVDA"):
    return DailyScore(
        symbol, session, as_of, overall, overall, 5, 5, 5, 5, None, "Low", "options,news"
    )


@pytest.fixture
def history(settings, database):
    return ScoreHistory(database, settings.config)


def test_nothing_saved_means_no_comparison(history):
    history.save(score(6))
    assert history.before("NVDA", THURSDAY) is None  # today's own score is not "before"
    assert history.before("AAPL", FRIDAY) is None


def test_the_last_score_before_the_open_is_kept(history):
    history.save(score(6))
    history.save(score(6.5, as_of=EVENING.replace(hour=13)))
    history.save(score(9, as_of=EVENING.replace(hour=16)))  # after Friday's open: too late
    assert history.before("NVDA", FRIDAY) == (THURSDAY, 6.5)


def test_an_older_run_never_replaces_a_newer_one(history):
    history.save(score(6, as_of=EVENING.replace(hour=13)))
    history.save(score(2))
    assert history.before("NVDA", FRIDAY) == (THURSDAY, 6)


def test_a_late_score_is_saved_when_there_is_no_other_and_marked(history, database):
    history.save(score(9, as_of=EVENING.replace(hour=16)))
    assert history.before("NVDA", FRIDAY) == (THURSDAY, 9)
    with database.connect() as db:
        assert db.execute("SELECT late FROM daily_scores").fetchone()[0] == 1


def test_scores_from_other_settings_are_not_compared(history, settings, database):
    history.save(score(6))
    config = settings.config.model_copy(deep=True)
    config.scoring.missing_factor_score = 4
    assert ScoreHistory(database, config).before("NVDA", FRIDAY) is None


def test_next_open_skips_the_weekend():
    assert next_open("NVDA", FRIDAY).astimezone(UTC) == datetime(2026, 12, 21, 14, 30, tzinfo=UTC)
    assert next_open("D05.SI", THURSDAY).astimezone(UTC) == datetime(2026, 12, 18, 1, tzinfo=UTC)
