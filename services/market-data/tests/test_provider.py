"""MarketDataProvider wiring and the Tiingo -> Yahoo fallback."""

from typing import Any

import pandas as pd
import pytest

from src.infrastructure.provider import (
    FallbackProvider,
    MarketDataProvider,
    build_provider,
    market_data_provider,
)
from src.infrastructure.tiingo_adapter import TiingoError, TiingoProvider
from src.infrastructure.yfinance_adapter import YahooProvider, YahooRateLimitedError
from src.routes import tickers


def _df(close: float) -> pd.DataFrame:
    return pd.DataFrame({"Close": [close]}, index=pd.to_datetime(["2024-01-02"]))


class FakeTiingo(TiingoProvider):
    def __init__(self, known: dict[str, float], up: bool = True) -> None:
        super().__init__("k")
        self.known = known
        self.up = up
        self.asked: list[str] = []

    def available(self) -> bool:
        return self.up

    async def fetch_prices(self, ticker: str, period: str = "5y") -> pd.DataFrame:
        self.asked.append(ticker)
        if ticker == "BOOM":
            raise TiingoError("boom")
        if ticker in self.known:
            return _df(self.known[ticker])
        return pd.DataFrame()


class FakeYahoo(YahooProvider):
    def __init__(self, throttle: bool = False) -> None:
        self.asked: list[str] = []
        self.throttle = throttle

    async def fetch_prices(self, ticker: str, period: str = "5y") -> pd.DataFrame:
        self.asked.append(ticker)
        return _df(1.0)

    async def fetch_prices_batch(
        self, tickers: list[str], period: str = "5y"
    ) -> dict[str, pd.DataFrame]:
        self.asked.extend(tickers)
        if self.throttle:
            raise YahooRateLimitedError(",".join(tickers), partial={})
        return {t: _df(1.0) for t in tickers}

    async def fetch_info(self, ticker: str) -> dict[str, Any]:
        return {"source": "yahoo"}


class TestWiring:
    def test_yahoo_provider_satisfies_interface(self) -> None:
        provider: MarketDataProvider = YahooProvider()
        assert provider.name == "yahoo"

    def test_routes_use_the_shared_provider(self) -> None:
        assert tickers.provider is market_data_provider

    @pytest.mark.parametrize("key", ["", "   "])
    def test_no_key_means_yahoo_only(self, key: str) -> None:
        assert isinstance(build_provider(key), YahooProvider)

    def test_key_enables_tiingo_with_yahoo_fallback(self) -> None:
        provider = build_provider("abc")
        assert isinstance(provider, FallbackProvider)
        assert isinstance(provider.primary, TiingoProvider)
        assert isinstance(provider.fallback, YahooProvider)

    def test_key_read_from_env(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("TIINGO_API_KEY", "from-env")
        assert isinstance(build_provider(), FallbackProvider)
        monkeypatch.setenv("TIINGO_API_KEY", "")
        assert isinstance(build_provider(), YahooProvider)


class TestFallbackBatch:
    async def test_routes_us_to_tiingo_and_rest_to_yahoo(self) -> None:
        tiingo, yahoo = FakeTiingo({"IEMG": 50.0, "NBIX": 120.0}), FakeYahoo()
        out = await FallbackProvider(tiingo, yahoo).fetch_prices_batch(
            ["IEMG", "1159094", "NBIX", "TEVA.TA", "ZZZZ"]
        )
        assert list(out) == ["IEMG", "1159094", "NBIX", "TEVA.TA", "ZZZZ"]
        assert out["IEMG"]["Close"].iloc[0] == 50.0
        assert tiingo.asked == ["IEMG", "NBIX", "ZZZZ"]
        assert yahoo.asked == ["1159094", "TEVA.TA", "ZZZZ"]  # ZZZZ unknown

    async def test_tiingo_error_falls_back(self) -> None:
        tiingo, yahoo = FakeTiingo({}), FakeYahoo()
        out = await FallbackProvider(tiingo, yahoo).fetch_prices_batch(["BOOM"])
        assert "BOOM" in out
        assert yahoo.asked == ["BOOM"]

    async def test_tiingo_cooling_down_goes_straight_to_yahoo(self) -> None:
        tiingo, yahoo = FakeTiingo({"AAPL": 1.0}, up=False), FakeYahoo()
        await FallbackProvider(tiingo, yahoo).fetch_prices_batch(["AAPL"])
        assert tiingo.asked == []
        assert yahoo.asked == ["AAPL"]

    async def test_yahoo_throttle_keeps_tiingo_results(self) -> None:
        tiingo, yahoo = FakeTiingo({"AAPL": 1.0}), FakeYahoo(throttle=True)
        with pytest.raises(YahooRateLimitedError) as info:
            await FallbackProvider(tiingo, yahoo).fetch_prices_batch(
                ["AAPL", "1159094"]
            )
        assert list(info.value.partial) == ["AAPL"]

    async def test_all_from_tiingo_skips_yahoo(self) -> None:
        tiingo, yahoo = FakeTiingo({"AAPL": 1.0}), FakeYahoo(throttle=True)
        out = await FallbackProvider(tiingo, yahoo).fetch_prices_batch(["AAPL"])
        assert list(out) == ["AAPL"]
        assert yahoo.asked == []


class TestFallbackSingle:
    async def test_single_prices(self) -> None:
        tiingo, yahoo = FakeTiingo({"AAPL": 7.0}), FakeYahoo()
        provider = FallbackProvider(tiingo, yahoo)
        assert (await provider.fetch_prices("AAPL"))["Close"].iloc[0] == 7.0
        assert (await provider.fetch_prices("BOOM"))["Close"].iloc[0] == 1.0
        assert (await provider.fetch_prices("1159094"))["Close"].iloc[0] == 1.0
        assert yahoo.asked == ["BOOM", "1159094"]

    async def test_info_comes_from_yahoo(self) -> None:
        provider = FallbackProvider(FakeTiingo({}), FakeYahoo())
        assert await provider.fetch_info("AAPL") == {"source": "yahoo"}
