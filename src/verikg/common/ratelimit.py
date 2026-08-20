"""The rate-limit budget (D-04).

`NFR-1` used to promise 500 passages/hour. On a free tier that is not achievable,
so D-04 replaces the promise with a measurement:

    Throughput is measured, not promised. A run declares a rate-limit budget
    (calls/minute and calls/day). The runner respects it and reports achieved
    throughput. Multi-day runs are normal and expected.

Two consequences show up directly in this file.

*Achieved, not configured.* :meth:`RateLimitBudget.snapshot` reports what the run
actually managed — elapsed wall time, calls made, calls/hour derived from those
two — never the configured ceiling. The configured number is an aspiration; only
the achieved number belongs in a paper.

*The day cap raises; it does not wait.* When the daily quota is gone the run has
nothing left to do today. It raises so the runner can checkpoint and resume
tomorrow (D-04, `NFR-3`). Sleeping until midnight would turn a nine-hour pause
into something indistinguishable from a hang.
"""

from __future__ import annotations

import time
from collections.abc import Callable

_SECONDS_PER_MINUTE = 60.0
_SECONDS_PER_HOUR = 3600.0


class DailyLimitReached(RuntimeError):  # noqa: N818 — name pinned by the D-04 contract
    """Today's call quota is spent. Checkpoint and resume tomorrow (D-04)."""


class RateLimitBudget:
    """Paces API calls to stay inside a provider's free-tier quota.

    ``sleep`` and ``clock`` are injected so the throttle can be tested against a
    fake clock. A unit suite that spends real wall-clock seconds proving a
    sleep happened is a broken unit suite, so no test here calls ``time.sleep``.

    ``calls_per_minute=None`` and ``calls_per_day=None`` both mean *unlimited*.
    That is the offline/stub path: cached and stubbed responses touch no API, so
    throttling them only slows the test suite down.
    """

    def __init__(
        self,
        calls_per_minute: int | None = None,
        calls_per_day: int | None = None,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._calls_per_minute = calls_per_minute
        self._calls_per_day = calls_per_day
        self._sleep = sleep
        self._clock = clock
        self._min_interval_s = _SECONDS_PER_MINUTE / calls_per_minute if calls_per_minute is not None else 0.0
        self._started_at = clock()
        self._last_call_at: float | None = None
        self._calls_today = 0
        self._calls_total = 0
        self._sleep_s_total = 0.0

    def acquire(self) -> None:
        """Block until the next call is allowed. Raises :class:`DailyLimitReached` when it never is.

        The day cap is checked *before* sleeping: there is no point pacing
        towards a call that today's quota will refuse anyway.
        """
        if self._calls_per_day is not None and self._calls_today >= self._calls_per_day:
            raise DailyLimitReached(
                f"daily budget of {self._calls_per_day} call(s) is spent "
                f"({self._calls_today} made); checkpoint and resume tomorrow (D-04)"
            )

        if self._last_call_at is not None and self._min_interval_s > 0.0:
            wait_s = self._min_interval_s - (self._clock() - self._last_call_at)
            if wait_s > 0.0:
                self._sleep(wait_s)
                self._sleep_s_total += wait_s

        self._last_call_at = self._clock()
        self._calls_today += 1
        self._calls_total += 1

    def snapshot(self) -> dict[str, object]:
        """The throughput block of ``runs/<run_id>/results.json``.

        Exactly these keys: ``calls_today``, ``calls_total``, ``elapsed_s``,
        ``achieved_calls_per_hour``, ``sleep_s_total``.

        ``calls_today`` is the counter the daily cap tests; ``calls_total`` is the
        counter for the lifetime of this budget object. They coincide inside one
        process — the constructor takes no resume seed, so a run picked up the
        next morning builds a fresh budget (D-04). They are reported separately
        because only ``calls_total`` is meaningful once the runner learns to
        carry a day counter across a checkpoint.

        ``achieved_calls_per_hour`` is ``None`` before any time has elapsed, not
        ``0.0`` — "not measured yet" is a different claim from "achieved nothing".
        """
        elapsed_s = self._clock() - self._started_at
        return {
            "calls_today": self._calls_today,
            "calls_total": self._calls_total,
            "elapsed_s": elapsed_s,
            "achieved_calls_per_hour": (
                self._calls_total / elapsed_s * _SECONDS_PER_HOUR if elapsed_s > 0.0 else None
            ),
            "sleep_s_total": self._sleep_s_total,
        }
