import pytest

from luck_or_skill.config import Backoff, RateLimit
from luck_or_skill.data.base import NoData, RateLimited, Transient
from luck_or_skill.data.ratelimit import AllowanceUsedUp, Caller, Cooling, RateLimiter


def limiter(database, clock, **limit):
    return RateLimiter(database, {"v": RateLimit(**limit)}, clock=clock, sleep=clock.sleep)


def caller(database, clock, **backoff):
    return Caller(
        limiter(database, clock, per_second=1000),
        Backoff(**backoff),
        sleep=clock.sleep,
        jitter=lambda: 0.0,
    )


def most_in_any_window(times, seconds):
    return max(sum(1 for t in times if start <= t < start + seconds) for start in times)


def test_never_exceeds_any_window(database, clock):
    limit = limiter(database, clock, per_second=3, per_minute=10)
    times = []
    for _ in range(45):
        limit.acquire("v")
        times.append(clock.now)
    assert most_in_any_window(times, 1) <= 3
    assert most_in_any_window(times, 60) <= 10


def test_two_processes_share_one_allowance(database, clock):
    cli, dashboard = (limiter(database, clock, per_minute=2) for _ in range(2))
    cli.acquire("v")
    dashboard.acquire("v")
    assert clock.slept == []
    cli.acquire("v")
    assert sum(clock.slept) >= 60


def test_daily_allowance_fails_fast_instead_of_waiting_hours(database, clock):
    limit = limiter(database, clock, per_day=25)
    for _ in range(25):
        limit.acquire("v")
    with pytest.raises(AllowanceUsedUp):
        limit.acquire("v")
    assert clock.slept == []


def test_vendor_without_a_limit_is_not_held_back(database, clock):
    limiter(database, clock, per_second=1).acquire("other")
    assert clock.slept == []


def test_429_backs_off_exponentially_then_succeeds(database, clock):
    replies = [RateLimited("429")] * 3 + ["ok"]

    def request():
        reply = replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply

    assert caller(database, clock, base_seconds=2)("v", request) == "ok"
    assert clock.slept == [2, 4, 8]


def test_backoff_respects_retry_after_and_the_maximum(database, clock):
    waits = [RateLimited("429", retry_after=30), RateLimited("429", retry_after=9999)]

    def request():
        if waits:
            raise waits.pop(0)
        return "ok"

    caller(database, clock, base_seconds=2, max_seconds=120)("v", request)
    assert clock.slept == [30, 120]


def test_gives_up_then_leaves_the_vendor_alone_for_a_while(database, clock):
    calls = []

    def request():
        calls.append(1)
        raise Transient("down")

    call = caller(database, clock, max_retries=2, cooldown_seconds=100)
    with pytest.raises(Transient, match="down"):
        call("v", request)
    assert len(calls) == 3
    with pytest.raises(Cooling):
        call("v", request)
    assert len(calls) == 3
    clock.now += 101
    with pytest.raises(Transient, match="down"):
        call("v", request)
    assert len(calls) == 6


def test_permanent_errors_are_not_retried(database, clock):
    calls = []

    def request():
        calls.append(1)
        raise NoData("nothing here")

    with pytest.raises(NoData):
        caller(database, clock)("v", request)
    assert len(calls) == 1
    assert clock.slept == []
