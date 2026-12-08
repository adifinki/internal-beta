"""Outgoing Yahoo calls are throttled, spaced with jitter, and back off together."""

import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.infrastructure import yfinance_adapter
from src.infrastructure.yahoo_throttle import YahooThrottle
from src.infrastructure.yfinance_adapter import (
    EXHAUSTED_COOLDOWN,
    MAX_COOLDOWN_WAIT,
    YahooRateLimitedError,
    _with_retry,  # pyright: ignore[reportPrivateUsage]
    fetch_ticker_search,
)
from tests.conftest import FakeClock

TOO_MANY = Exception("429 Too Many Requests")


class TestYahooThrottle:
    async def test_caps_calls_in_flight(self) -> None:
        throttle = YahooThrottle(max_concurrent=3, min_interval=0)
        in_flight = 0
        peak = 0

        async def call() -> None:
            nonlocal in_flight, peak
            async with throttle.slot():
                in_flight += 1
                peak = max(peak, in_flight)
                await asyncio.sleep(0.01)
                in_flight -= 1

        await asyncio.gather(*(call() for _ in range(12)))

        assert peak == 3

    async def test_spaces_call_starts_with_jitter(self, fake_clock: FakeClock) -> None:
        jitters = iter([0.5, 1.5, 1.0])
        throttle = YahooThrottle(
            min_interval=1.0,
            clock=fake_clock,
            sleep=fake_clock.sleep,
            jitter=lambda _lo, _hi: next(jitters),
        )
        starts: list[float] = []

        for _ in range(3):
            async with throttle.slot():
                starts.append(fake_clock.now)

        # gaps follow the jittered spacing: 0.5s, then 1.5s
        assert [b - a for a, b in zip(starts, starts[1:], strict=False)] == [0.5, 1.5]

    async def test_cooldown_holds_every_caller(self, fake_clock: FakeClock) -> None:
        throttle = YahooThrottle(
            min_interval=0, clock=fake_clock, sleep=fake_clock.sleep
        )
        throttle.note_rate_limited(5.0)
        start = fake_clock.now

        async with throttle.slot():
            entered = fake_clock.now

        assert entered - start == pytest.approx(5.0)
        assert throttle.cooldown_remaining() == 0

    def test_cooldown_only_extends(self, fake_clock: FakeClock) -> None:
        throttle = YahooThrottle(clock=fake_clock)
        throttle.note_rate_limited(10.0)
        throttle.note_rate_limited(2.0)

        assert throttle.cooldown_remaining() == pytest.approx(10.0)


class TestWithRetry:
    async def test_rate_limit_backs_off_with_jitter_then_succeeds(
        self, yahoo_throttle: YahooThrottle, fake_clock: FakeClock
    ) -> None:
        call = AsyncMock(side_effect=[TOO_MANY, TOO_MANY, "ok"])

        with patch.object(
            yfinance_adapter.random, "uniform", side_effect=lambda lo, hi: hi
        ) as uniform:
            result = await _with_retry(call, "IEMG")

        assert result == "ok"
        # full-jitter windows: 1-2s, then 1-4s
        assert [c.args for c in uniform.call_args_list] == [(1.0, 2.0), (1.0, 4.0)]
        assert fake_clock.now - 1000.0 >= 2.0 + 4.0

    async def test_backoff_is_shared_by_concurrent_callers(
        self, yahoo_throttle: YahooThrottle, fake_clock: FakeClock
    ) -> None:
        throttled = AsyncMock(side_effect=[TOO_MANY, "ok"])
        await _with_retry(throttled, "IEMG")  # starts a 1-2s cooldown

        backoff_end = fake_clock.now
        other_start: list[float] = []

        async def other() -> str:
            other_start.append(fake_clock.now)
            return "ok"

        yahoo_throttle.note_rate_limited(3.0)  # a concurrent caller got a 429
        await _with_retry(other, "NBIX")

        assert other_start[0] >= backoff_end + 3.0

    async def test_exhausted_retries_start_cooldown(
        self, yahoo_throttle: YahooThrottle
    ) -> None:
        call = AsyncMock(side_effect=TOO_MANY)

        with pytest.raises(YahooRateLimitedError):
            await _with_retry(call, "IEMG")

        assert call.await_count == 3
        assert yahoo_throttle.cooldown_remaining() == pytest.approx(EXHAUSTED_COOLDOWN)

    async def test_long_cooldown_fails_fast_with_retry_after(
        self, yahoo_throttle: YahooThrottle
    ) -> None:
        yahoo_throttle.note_rate_limited(MAX_COOLDOWN_WAIT + 15.2)
        call = AsyncMock(return_value="ok")

        with pytest.raises(YahooRateLimitedError) as info:
            await _with_retry(call, "IEMG")

        call.assert_not_awaited()  # Yahoo was not called
        assert info.value.retry_after == 26

    async def test_short_cooldown_waits_instead_of_failing(
        self, yahoo_throttle: YahooThrottle, fake_clock: FakeClock
    ) -> None:
        yahoo_throttle.note_rate_limited(MAX_COOLDOWN_WAIT - 1)
        call = AsyncMock(return_value="ok")

        assert await _with_retry(call, "IEMG") == "ok"
        assert fake_clock.sleeps == [pytest.approx(MAX_COOLDOWN_WAIT - 1)]

    @patch("src.infrastructure.yfinance_adapter.yf.Search")
    async def test_search_skips_yahoo_during_long_cooldown(
        self, mock_search: MagicMock, yahoo_throttle: YahooThrottle
    ) -> None:
        yahoo_throttle.note_rate_limited(60)

        assert await fetch_ticker_search("apple") == []
        mock_search.assert_not_called()
