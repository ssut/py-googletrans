"""Async circuit breaker used to protect each engine channel.

A channel that starts returning blocks/exceptions is "opened" (skipped)
for a cooldown period, then "half-opened" to let a probe request through.
If the probe succeeds the channel closes again — this is the core of the
self-healing behaviour and requires no human intervention.
"""

from __future__ import annotations

import time
from enum import Enum
from typing import Optional


class BreakerState(Enum):
    CLOSED = "closed"
    OPEN = "open"
    HALF_OPEN = "half-open"


class CircuitBreaker:
    def __init__(
        self,
        failure_threshold: int = 3,
        cooldown_seconds: float = 30.0,
        half_open_probes: int = 1,
    ):
        self.failure_threshold = failure_threshold
        self.cooldown_seconds = cooldown_seconds
        self.half_open_probes = half_open_probes

        self._state = BreakerState.CLOSED
        self._failures = 0
        self._opened_at = 0.0
        self._probes_in_flight = 0
        self._probes_allowed = 0

        # stats
        self.total_calls = 0
        self.total_failures = 0
        self.total_successes = 0
        self.consecutive_successes = 0

    # ------------------------------------------------------------------
    @property
    def state(self) -> BreakerState:
        if self._state is BreakerState.OPEN:
            if time.monotonic() - self._opened_at >= self.cooldown_seconds:
                self._state = BreakerState.HALF_OPEN
                self._probes_allowed = self.half_open_probes
                self._probes_in_flight = 0
        return self._state

    def allow(self) -> bool:
        """Whether a call may proceed right now."""
        state = self.state
        if state is BreakerState.CLOSED:
            return True
        if state is BreakerState.HALF_OPEN:
            if self._probes_in_flight < self._probes_allowed:
                self._probes_in_flight += 1
                return True
            return False
        return False

    def record_success(self) -> None:
        self.total_calls += 1
        self.total_successes += 1
        self.consecutive_successes += 1
        if self._state is BreakerState.HALF_OPEN:
            self._close()
        elif self._state is BreakerState.OPEN:
            self._close()
        self._failures = 0

    def record_failure(self) -> None:
        self.total_calls += 1
        self.total_failures += 1
        self.consecutive_successes = 0
        if self._state is BreakerState.HALF_OPEN:
            self._open()
        else:
            self._failures += 1
            if self._failures >= self.failure_threshold:
                self._open()

    def _open(self) -> None:
        self._state = BreakerState.OPEN
        self._opened_at = time.monotonic()
        self._failures = 0
        self._probes_in_flight = 0

    def _close(self) -> None:
        self._state = BreakerState.CLOSED
        self._failures = 0
        self._probes_in_flight = 0
        self._probes_allowed = 0

    # ------------------------------------------------------------------
    def snapshot(self) -> dict:
        return {
            "state": self.state.value,
            "failures": self._failures,
            "total_calls": self.total_calls,
            "total_successes": self.total_successes,
            "total_failures": self.total_failures,
        }
