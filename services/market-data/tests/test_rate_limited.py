"""Throttled path: when Yahoo rate-limits us, answer 503 + Retry-After.

Before, the adapter swallowed the throttle, returned empty data, and
/tickers/returns answered 400 Bad Request, which callers treated as fatal.
"""

from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from src.infrastructure import yfinance_adapter
from src.infrastructure.yfinance_adapter import (
    RATE_LIMIT_RETRY_AFTER,
    YahooRateLimitedError,
    fetch_financials,
    fetch_prices,
    fetch_prices_batch,
)
from src.main import app

TOO_MANY = Exception("Too Many Requests. Rate limited. Try after a while.")


@pytest.fixture(autouse=True)
def no_backoff_sleep() -> Any:
    with patch.object(yfinance_adapter.asyncio, "sleep", AsyncMock()):
        yield


class FakeRedis:
    def __init__(self) -> None:
        self.store: dict[str, str] = {}

    async def get(self, key: str) -> str | None:
        return self.store.get(key)

    async def set(self, key: str, value: str, ex: int | None = None) -> None:
        self.store[key] = value


@pytest.fixture
def redis() -> FakeRedis:
    fake = FakeRedis()
    app.state.redis = fake
    return fake


@pytest.fixture
def client(redis: FakeRedis) -> TestClient:
    return TestClient(app)


def _prices() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "Open": [1.0, 2.0],
            "High": [1.0, 2.0],
            "Low": [1.0, 2.0],
            "Close": [1.0, 2.0],
            "Volume": [1, 1],
            "Dividends": [0.0, 0.0],
            "Stock Splits": [0.0, 0.0],
        },
        index=pd.to_datetime(["2024-01-02", "2024-01-03"]),
    )


def _throttled_ticker() -> MagicMock:
    ticker = MagicMock()
    ticker.history.side_effect = TOO_MANY
    ticker.get_info.side_effect = TOO_MANY
    type(ticker).financials = property(lambda _self: (_ for _ in ()).throw(TOO_MANY))
    return ticker


class TestAdapter:
    @patch("src.infrastructure.yfinance_adapter.yf.Ticker")
    async def test_fetch_prices_raises_instead_of_returning_empty(
        self, mock_ticker: MagicMock
    ) -> None:
        mock_ticker.return_value = _throttled_ticker()

        with pytest.raises(YahooRateLimitedError) as info:
            await fetch_prices("IEMG", "5y")

        assert info.value.retry_after == RATE_LIMIT_RETRY_AFTER
        assert mock_ticker.return_value.history.call_count == 3  # all retries used

    @patch("src.infrastructure.yfinance_adapter.yf.Ticker")
    async def test_non_throttle_errors_still_return_empty(
        self, mock_ticker: MagicMock
    ) -> None:
        mock_ticker.return_value.history.side_effect = ValueError("boom")

        df = await fetch_prices("IEMG", "5y")

        assert df.empty

    @patch("src.infrastructure.yfinance_adapter.yf.Ticker")
    async def test_fetch_financials_raises_when_throttled(
        self, mock_ticker: MagicMock
    ) -> None:
        mock_ticker.return_value = _throttled_ticker()

        with pytest.raises(YahooRateLimitedError):
            await fetch_financials("NBIX")

    @patch("src.infrastructure.yfinance_adapter.fetch_prices")
    async def test_batch_raises_with_partial_results(
        self, mock_fetch: AsyncMock
    ) -> None:
        async def fake(ticker: str, period: str) -> pd.DataFrame:
            if ticker == "IEMG":
                raise YahooRateLimitedError(ticker)
            return _prices()

        mock_fetch.side_effect = fake

        with pytest.raises(YahooRateLimitedError) as info:
            await fetch_prices_batch(["IEMG", "NBIX"], "5y")

        assert list(info.value.partial) == ["NBIX"]
        assert "IEMG" in str(info.value)


class TestRoutes:
    @patch("src.routes.tickers.provider.fetch_prices_batch")
    def test_returns_answers_503_with_retry_after(
        self, mock_fetch: AsyncMock, client: TestClient, redis: FakeRedis
    ) -> None:
        mock_fetch.side_effect = YahooRateLimitedError(
            "IEMG", partial={"NBIX": _prices()}
        )

        resp = client.get(
            "/tickers/returns",
            params={"tickers": ["IEMG", "NBIX"], "period": "10y"},
        )

        assert resp.status_code == 503
        assert resp.headers["Retry-After"] == str(RATE_LIMIT_RETRY_AFTER)
        body = resp.json()
        assert body["code"] == "data_provider_busy"
        assert "try again in a minute" in body["detail"].lower()
        # What Yahoo did return is cached for the retry
        assert "prices:NBIX:10y" in redis.store
        assert "prices:IEMG:10y" not in redis.store

    @patch("src.routes.tickers.provider.fetch_prices_batch")
    def test_prices_answers_503(
        self, mock_fetch: AsyncMock, client: TestClient
    ) -> None:
        mock_fetch.side_effect = YahooRateLimitedError("IEMG")

        resp = client.get("/tickers/prices", params={"tickers": ["IEMG"]})

        assert resp.status_code == 503

    @patch("src.routes.tickers.provider.fetch_info")
    def test_info_answers_503(
        self, mock_info: AsyncMock, client: TestClient, redis: FakeRedis
    ) -> None:
        mock_info.side_effect = YahooRateLimitedError("info:IEMG")

        resp = client.get("/tickers/IEMG/info")

        assert resp.status_code == 503
        assert "Retry-After" in resp.headers
        assert "info:IEMG" not in redis.store

    @patch("src.routes.tickers.provider.fetch_info")
    def test_cached_null_info_is_a_miss_not_a_500(
        self, mock_info: AsyncMock, client: TestClient, redis: FakeRedis
    ) -> None:
        # What the 2026-12-08 incident left in Redis for IEMG
        redis.store["info:IEMG"] = "null"
        mock_info.return_value = {"sector": "ETF"}

        resp = client.get("/tickers/IEMG/info")

        assert resp.status_code == 200
        assert resp.json() == {"sector": "ETF"}
        assert redis.store["info:IEMG"] == '{"sector": "ETF"}'

    @patch("src.infrastructure.yfinance_adapter.yf.Ticker")
    async def test_adapter_maps_none_info_to_empty(
        self, mock_ticker: MagicMock
    ) -> None:
        mock_ticker.return_value.get_info.return_value = None

        assert await yfinance_adapter.fetch_ticker_info("IEMG") == {}

    @patch("src.routes.tickers.provider.fetch_prices_batch")
    def test_no_data_without_throttle_is_still_400(
        self, mock_fetch: AsyncMock, client: TestClient
    ) -> None:
        mock_fetch.return_value = {}

        resp = client.get("/tickers/returns", params={"tickers": ["NOPE"]})

        assert resp.status_code == 400


class TestScreener:
    @patch("src.routes.screener._load_universes")
    @patch("src.routes.screener.get_info_cached")
    @patch("src.routes.screener._fetch_quality_single")
    def test_throttled_screen_is_returned_but_not_cached(
        self,
        mock_quality: AsyncMock,
        mock_info: AsyncMock,
        mock_universes: MagicMock,
        client: TestClient,
        redis: FakeRedis,
    ) -> None:
        mock_universes.return_value = ["IEMG", "NBIX"]

        async def info(ticker: str, _redis: Any) -> dict[str, Any]:
            if ticker == "IEMG":
                raise YahooRateLimitedError(ticker)
            return {"forwardPE": 10.0, "sector": "Healthcare"}

        mock_info.side_effect = info
        mock_quality.return_value = {"quality_score": 80, "garp_score": 70}

        resp = client.get("/screener/cheap-quality", params={"universe": ["us"]})

        assert resp.status_code == 200
        assert "event: result" in resp.text
        assert not any(k.startswith("screener:") for k in redis.store)
