"""Rate-limit budget tests (D-04).

No test in this file calls the real :func:`time.sleep`. The budget takes its
clock and its sleep as constructor arguments precisely so the throttle can be
proven in microseconds; a unit suite that burns real seconds to watch a timer is
a broken unit suite.
"""

from __future__ import annotations

import pytest

from verikg.common.ratelimit import DailyLimitReached, RateLimitBudget


class FakeClock:
    """A monotonic clock that only moves when something sleeps or we push it.

    ``sleep`` advances the clock, mirroring what a real sleep does — a fake that
    slept without time passing would let the throttle test pass for the wrong
    reason.
    """

    def __init__(self) -> None:
        self.now = 0.0
        self.sleeps: list[float] = []

    def time(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds

    def advance(self, seconds: float) -> None:
        self.now += seconds


def budget(
    calls_per_minute: int | None = None,
    calls_per_day: int | None = None,
) -> tuple[RateLimitBudget, FakeClock]:
    clock = FakeClock()
    limiter = RateLimitBudget(
        calls_per_minute=calls_per_minute,
        calls_per_day=calls_per_day,
        sleep=clock.sleep,
        clock=clock.time,
    )
    return limiter, clock


def test_first_call_never_waits() -> None:
    limiter, clock = budget(calls_per_minute=6)
    limiter.acquire()
    assert clock.sleeps == []


def test_per_minute_throttle_sleeps_the_remaining_interval() -> None:
    """6 calls/minute is one call every 10s; back-to-back calls wait the full 10s."""
    limiter, clock = budget(calls_per_minute=6)
    limiter.acquire()
    limiter.acquire()
    limiter.acquire()

    assert clock.sleeps == [pytest.approx(10.0), pytest.approx(10.0)]
    assert limiter.snapshot()["sleep_s_total"] == pytest.approx(20.0)


def test_throttle_only_waits_for_the_time_not_already_spent() -> None:
    """Work done between calls counts against the interval; it is not slept twice."""
    limiter, clock = budget(calls_per_minute=6)
    limiter.acquire()
    clock.advance(4.0)  # the API call itself took 4s
    limiter.acquire()

    assert clock.sleeps == [pytest.approx(6.0)]


def test_no_sleep_when_the_interval_has_already_passed() -> None:
    limiter, clock = budget(calls_per_minute=6)
    limiter.acquire()
    clock.advance(30.0)
    limiter.acquire()

    assert clock.sleeps == []
    assert limiter.snapshot()["sleep_s_total"] == 0.0


def test_unlimited_mode_never_sleeps() -> None:
    """The stub/offline path: cached responses touch no API, so pacing them is waste."""
    limiter, clock = budget()
    for _ in range(100):
        limiter.acquire()

    assert clock.sleeps == []
    assert limiter.snapshot()["calls_total"] == 100


def test_daily_cap_raises_rather_than_sleeping_until_midnight() -> None:
    """D-04: the run checkpoints and resumes tomorrow. Blocking a laptop for 9h is a hang."""
    limiter, clock = budget(calls_per_day=3)
    for _ in range(3):
        limiter.acquire()

    with pytest.raises(DailyLimitReached):
        limiter.acquire()
    assert clock.sleeps == []


def test_a_refused_call_is_not_counted() -> None:
    limiter, _ = budget(calls_per_day=2)
    limiter.acquire()
    limiter.acquire()
    with pytest.raises(DailyLimitReached):
        limiter.acquire()

    snap = limiter.snapshot()
    assert snap["calls_today"] == 2
    assert snap["calls_total"] == 2


def test_day_cap_is_checked_before_the_throttle_sleeps() -> None:
    """No point pacing towards a call today's quota will refuse anyway."""
    limiter, clock = budget(calls_per_minute=6, calls_per_day=1)
    limiter.acquire()
    with pytest.raises(DailyLimitReached):
        limiter.acquire()

    assert clock.sleeps == []


def test_unlimited_day_budget_never_raises() -> None:
    limiter, _ = budget(calls_per_day=None)
    for _ in range(50):
        limiter.acquire()
    assert limiter.snapshot()["calls_today"] == 50


def test_achieved_rate_is_measured_not_promised() -> None:
    """D-04 reports what the run managed, never the configured ceiling."""
    limiter, clock = budget(calls_per_minute=6)
    limiter.acquire()
    limiter.acquire()  # sleeps 10s
    limiter.acquire()  # sleeps 10s
    clock.advance(10.0)

    snap = limiter.snapshot()
    assert snap["elapsed_s"] == pytest.approx(30.0)
    assert snap["calls_total"] == 3
    # 3 calls in 30s -> 360 calls/hour, well under the 360/hr the ceiling allows.
    assert snap["achieved_calls_per_hour"] == pytest.approx(360.0)


def test_achieved_rate_is_none_before_any_time_has_elapsed() -> None:
    """ "Not measured yet" is a different claim from "achieved nothing"."""
    limiter, _ = budget()
    assert limiter.snapshot()["achieved_calls_per_hour"] is None


def test_snapshot_keys_are_the_documented_contract() -> None:
    limiter, _ = budget()
    assert set(limiter.snapshot()) == {
        "calls_today",
        "calls_total",
        "elapsed_s",
        "achieved_calls_per_hour",
        "sleep_s_total",
    }
