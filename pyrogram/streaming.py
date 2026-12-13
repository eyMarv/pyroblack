#  Pyroblack - Telegram MTProto API Client Library for Python
#  Copyright (C) 2017-2024 Dan <https://github.com/delivrance>
#  Copyright (C) 2024-present eyMarv <https://github.com/eyMarv>
#  Maintainer: irisXDR <https://github.com/irisXDR>
#
#  This file is part of Pyroblack.
#
#  Pyroblack is free software: you can redistribute it and/or modify
#  it under the terms of the GNU Lesser General Public License as published
#  by the Free Software Foundation, either version 3 of the License, or
#  (at your option) any later version.
#
#  Pyroblack is distributed in the hope that it will be useful,
#  but WITHOUT ANY WARRANTY; without even the implied warranty of
#  MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
#  GNU Lesser General Public License for more details.
#
#  Pyroblack is a continuation fork of Pyrogram <https://github.com/pyrogram/pyrogram>
#
#  You should have received a copy of the GNU Lesser General Public License
#  along with Pyroblack.  If not, see <http://www.gnu.org/licenses/>.

"""Bounded in-flight accounting for media downloads.

Every ``upload.GetFile`` response materializes a full chunk (up to 1 MiB)
in process memory. With many concurrent streams, uncontrolled buffering
is what actually drives RSS — not the number of open connections.

:class:`ByteBudget` caps the *total* bytes that may be in-flight or
buffered at any moment, across every :class:`~pyrogram.Client` in the
process. Fetchers block on :meth:`ByteBudget.acquire` once the budget is
exhausted, so downloads degrade into queueing instead of memory growth.
"""

from __future__ import annotations

import asyncio
import time
import weakref


class ByteBudget:
    """Async byte-counting semaphore shared across clients and streams.

    ``total`` is the maximum number of bytes allowed to be checked out at
    once. A ``total`` of 0 disables the budget entirely: every acquire
    passes through immediately.
    """

    def __init__(self, total: int = 0) -> None:
        self._total = max(0, int(total))
        self._used = 0
        self._cond: asyncio.Condition | None = None

    def _condition(self) -> asyncio.Condition:
        # Created lazily so a budget instantiated before the loop starts
        # (e.g. at import/config time) never binds to the wrong loop.
        if self._cond is None:
            self._cond = asyncio.Condition()
        return self._cond

    async def acquire(self, n: int) -> int:
        """Reserve ``n`` bytes, waiting until they fit the budget.

        Returns the amount actually granted (``min(n, total)``) so a
        request larger than the whole budget still proceeds alone rather
        than deadlocking.
        """
        granted = min(int(n), self._total)
        if granted <= 0:
            return 0
        cond = self._condition()
        async with cond:
            while self._used + granted > self._total:
                await cond.wait()
            self._used += granted
        return granted

    async def release(self, n: int) -> None:
        """Return ``n`` bytes to the budget."""
        if n <= 0:
            return
        cond = self._condition()
        async with cond:
            self._used = max(0, self._used - int(n))
            cond.notify_all()

    def set_total(self, total: int) -> None:
        """Resize the budget. Safe while transfers are running: shrinking
        below current usage just makes new acquires wait until usage
        drains under the new cap."""
        self._total = max(0, int(total))

    @property
    def total(self) -> int:
        return self._total

    @property
    def used(self) -> int:
        return self._used


class RequestGate:
    """Adaptive AIMD concurrency limiter for Telegram requests.

    One gate is shared per (client, DC) media pool, so all streams on a
    given account collectively feel its rate-limit pressure:

    * ``flood=True`` on release  → slots halve (min 1), clamped for
      ``cooldown_s`` — Telegram told us to slow down.
    * ``pressure=True``          → one slot is shed — the invoke took
      long enough that it almost certainly slept internally.
    * clean release              → after ``increase_every`` consecutive
      successes (and once any clamp expires) slots grow by 1, up to
      ``max_slots``.

    Workers must :meth:`acquire` before invoking and :meth:`release`
    exactly once afterwards. Slots never drop below 1, so progress is
    guaranteed — a gate can only slow a lane, never deadlock it.
    """

    __slots__ = (
        "max_slots",
        "slots",
        "in_flight",
        "_cond",
        "_successes",
        "_clamp_until",
        "_cooldown_s",
        "_increase_every",
        "_pressure_threshold_s",
    )

    def __init__(
        self,
        max_slots: int,
        cooldown_s: float = 30.0,
        increase_every: int = 8,
        pressure_threshold_s: float = 1.5,
    ) -> None:
        self.max_slots = max(1, int(max_slots))
        self.slots = self.max_slots
        self.in_flight = 0
        self._cond: asyncio.Condition | None = None
        self._successes = 0
        self._clamp_until = 0.0
        self._cooldown_s = cooldown_s
        self._increase_every = max(1, increase_every)
        self._pressure_threshold_s = pressure_threshold_s

    def _condition(self) -> asyncio.Condition:
        if self._cond is None:
            self._cond = asyncio.Condition()
        return self._cond

    async def acquire(self) -> None:
        cond = self._condition()
        async with cond:
            while self.in_flight >= self.slots:
                await cond.wait()
            self.in_flight += 1

    async def release(
        self, *, flood: bool = False, pressure: bool = False
    ) -> None:
        cond = self._condition()
        async with cond:
            self.in_flight = max(0, self.in_flight - 1)
            now = time.monotonic()
            if flood:
                # Parallel workers normally observe the same FloodWait episode
                # together. Treat simultaneous reports as one congestion signal:
                # halving once is a useful correction, but halving once per worker
                # collapses an eight-slot lane to one slot from a single server
                # episode and needlessly extends multi-GiB transfers.
                if self._clamp_until <= now:
                    self.slots = max(1, self.slots // 2)
                    self._clamp_until = now + self._cooldown_s
                self._successes = 0
            elif pressure:
                # A slow fixed-size media chunk is not a reliable congestion
                # signal: once throughput falls enough for the request to cross
                # the latency threshold, reducing concurrency lowers aggregate
                # throughput again and creates a positive-feedback collapse.
                # Treat latency only as a reason not to grow immediately. Real
                # Telegram pressure is signalled explicitly through FloodWait.
                self._successes = 0
                self._clamp_until = now + self._cooldown_s / 3
            else:
                self._successes += 1
                if (
                    self._successes >= self._increase_every
                    and self.slots < self.max_slots
                    and now >= self._clamp_until
                ):
                    self.slots += 1
                    self._successes = 0
            cond.notify_all()


_default_budget = ByteBudget(0)


def get_download_budget() -> ByteBudget:
    """Return the process-wide download budget shared by all clients."""
    return _default_budget


def set_download_budget(total_bytes: int) -> ByteBudget:
    """Resize the process-wide download budget.

    Call once at startup (before starting clients), or pass
    ``download_budget_bytes`` to the :class:`~pyrogram.Client`
    constructor — both configure the same shared instance.
    """
    _default_budget.set_total(total_bytes)
    return _default_budget


class TokenBucket:
    """Classic token bucket rate limiter (ported from wzgram).

    Tokens accrue at ``rate``/s up to ``burst``; :meth:`acquire` sleeps just
    long enough for the deficit to refill. The wait is served while holding
    the lock — sleeping outside it woke every waiter at once for one token,
    which spun under exactly the load the limiter exists for. ``asyncio.Lock``
    hands the lock over in order, so admission is first-come-first-served.
    """

    def __init__(self, rate: float, burst: float | None = None) -> None:
        self._rate = rate
        self._burst = burst if burst is not None else rate
        self._tokens = float(self._burst)
        self._last_refill = time.monotonic()
        self._lock = asyncio.Lock()
        self._total_taken = 0

    @property
    def rate(self) -> float:
        return self._rate

    @rate.setter
    def rate(self, value: float) -> None:
        self._refill()
        self._rate = value

    @property
    def available(self) -> float:
        self._refill()
        return self._tokens

    def _refill(self) -> None:
        now = time.monotonic()
        elapsed = now - self._last_refill
        self._tokens = min(self._burst, self._tokens + elapsed * self._rate)
        self._last_refill = now

    def _try_consume(self, tokens: float = 1.0) -> bool:
        self._refill()
        if self._tokens >= tokens:
            self._tokens -= tokens
            self._total_taken += tokens
            return True
        return False

    def _wait_time(self, tokens: float = 1.0) -> float:
        self._refill()
        if self._tokens >= tokens:
            return 0.0
        return (tokens - self._tokens) / max(self._rate, 0.0001)

    async def acquire(self, tokens: float = 1.0) -> None:
        async with self._lock:
            while True:
                self._refill()

                if self._tokens >= tokens:
                    self._tokens -= tokens
                    self._total_taken += tokens
                    return

                await asyncio.sleep((tokens - self._tokens) / max(self._rate, 0.0001))

    def congestion(self) -> float:
        if self._burst <= 0:
            return 0.0
        return 1.0 - (self.available / self._burst)


class AdaptiveBucket(TokenBucket):
    """Token bucket that tunes its own rate on feedback (wzgram AIMD).

    ``on_success`` ramps the rate up by ``step`` once per second of sustained
    success (up to ``ceiling``); ``on_flood`` cuts it by ``backoff`` (down to
    ``floor``) when Telegram answers a FloodWait. Upload workers report into
    the bucket so a flood on any lane slows the whole producer.
    """

    def __init__(
        self,
        rate: float,
        ceiling: float,
        burst: float | None = None,
        floor: float = 1.0,
        step: float = 0.5,
        backoff: float = 0.85,
    ) -> None:
        super().__init__(rate, burst)
        self._ceiling = ceiling
        self._floor = floor
        self._step = step
        self._backoff = backoff
        self._last_up = time.monotonic()
        self._last_down = 0.0

    def on_success(self) -> None:
        now = time.monotonic()
        if now - self._last_up >= 1.0 and now - self._last_down >= 2.0:
            self._last_up = now
            self.rate = min(self.rate + self._step, self._ceiling)

    def on_flood(self) -> None:
        now = time.monotonic()
        if now - self._last_down >= 1.0:
            self._last_down = now
            self._last_up = now
            self.rate = max(self.rate * self._backoff, self._floor)

    @property
    def last_flood_at(self) -> float:
        return self._last_down


class ReadAhead:
    """Borrows read-ahead slots from a client-wide budget and always gives them back.

    The budget is shared by every transfer, so a transfer that ends with chunks
    still buffered — a short read, an early abort — has to return those slots
    or the pool bleeds away one transfer at a time.
    """

    __slots__ = ("_budget", "_held")

    def __init__(self, budget: asyncio.Semaphore) -> None:
        self._budget = budget
        self._held = 0

    async def acquire(self) -> None:
        await self._budget.acquire()
        self._held += 1

    def release(self) -> None:
        if self._held:
            self._held -= 1
            self._budget.release()

    def release_all(self) -> None:
        while self._held:
            self.release()


_transfer_budgets: weakref.WeakKeyDictionary = weakref.WeakKeyDictionary()


def transfer_budget(size: int) -> asyncio.Semaphore:
    """Return the per-loop semaphore bounding in-flight transfer parts.

    Keyed by event loop and weakly held, so every client on one loop shares
    the same read-ahead budget instead of each growing its own.
    """
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        loop = asyncio.get_event_loop()

    budget = _transfer_budgets.get(loop)

    if budget is None:
        budget = asyncio.Semaphore(size)
        _transfer_budgets[loop] = budget

    return budget
