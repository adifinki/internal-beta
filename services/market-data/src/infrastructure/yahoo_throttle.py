# Process-wide gate for every outgoing Yahoo Finance call.
#
# A single screen used to fan out hundreds of yfinance calls at once (screener
# batches, batch-beta, returns over 5y and 10y). Yahoo answers bursts with 429s.
# This gate keeps the whole process polite, across all concurrent requests:
#   - at most `max_concurrent` calls in flight
#   - call starts spaced by `min_interval`, with jitter so they do not line up
#   - when Yahoo throttles any call, a shared cooldown pauses every caller

import asyncio
import random
import time
from collections.abc import AsyncGenerator, Awaitable, Callable
from contextlib import asynccontextmanager

MAX_CONCURRENT = 4
MIN_INTERVAL = 0.25  # seconds between call starts, jittered ±50%


class YahooThrottle:
    def __init__(
        self,
        max_concurrent: int = MAX_CONCURRENT,
        min_interval: float = MIN_INTERVAL,
        *,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], Awaitable[None]] | None = None,
        jitter: Callable[[float, float], float] = random.uniform,
    ) -> None:
        self._semaphore = asyncio.Semaphore(max_concurrent)
        self._lock = asyncio.Lock()
        self._min_interval = min_interval
        self._clock = clock
        self._sleep = sleep or asyncio.sleep
        self._jitter = jitter
        self._next_start = 0.0
        self._cooldown_until = 0.0

    def cooldown_remaining(self) -> float:
        """Seconds until Yahoo calls may start again (0 when not cooling down)."""
        return max(0.0, self._cooldown_until - self._clock())

    def note_rate_limited(self, seconds: float) -> None:
        """Yahoo throttled us: hold every caller back for `seconds`."""
        self._cooldown_until = max(self._cooldown_until, self._clock() + seconds)

    @asynccontextmanager
    async def slot(self) -> AsyncGenerator[None]:
        """Wait for a free, spaced, non-cooling-down slot, then run the call."""
        async with self._semaphore:
            async with self._lock:
                while True:
                    wait = max(self._next_start, self._cooldown_until) - self._clock()
                    if wait <= 0:
                        break
                    await self._sleep(wait)
                spacing = self._min_interval * self._jitter(0.5, 1.5)
                self._next_start = self._clock() + spacing
            yield
