"""Shared fixtures: every test gets a fresh Yahoo throttle on a fake clock.

The throttle is process-wide state; without this, a cooldown started by one
test (or real sleeps) would leak into the next.
"""

from collections.abc import Iterator

import pytest

from src.infrastructure import yfinance_adapter
from src.infrastructure.yahoo_throttle import YahooThrottle


class FakeClock:
    def __init__(self) -> None:
        self.now = 1000.0
        self.sleeps: list[float] = []

    def __call__(self) -> float:
        return self.now

    async def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


@pytest.fixture
def fake_clock() -> FakeClock:
    return FakeClock()


@pytest.fixture(autouse=True)
def yahoo_throttle(fake_clock: FakeClock) -> Iterator[YahooThrottle]:
    throttle = YahooThrottle(clock=fake_clock, sleep=fake_clock.sleep)
    original = yfinance_adapter._throttle  # pyright: ignore[reportPrivateUsage]
    yfinance_adapter._throttle = throttle  # pyright: ignore[reportPrivateUsage]
    yield throttle
    yfinance_adapter._throttle = original  # pyright: ignore[reportPrivateUsage]
