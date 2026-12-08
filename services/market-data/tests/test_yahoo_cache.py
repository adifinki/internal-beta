"""Repeat requests are served from Redis and never reach Yahoo.

Uses a dict-backed fake Redis so cache writes from the first request are
visible to the second.
"""

import json
from typing import Any
from unittest.mock import AsyncMock, patch

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from src.infrastructure.redis_cache import (
    PRICES_TTL,
    RETURNS_TTL,
    get_returns_cache_key,
)
from src.main import app
from src.models import Period


class FakeRedis:
    def __init__(self) -> None:
        self.store: dict[str, str] = {}
        self.ttls: dict[str, int | None] = {}

    async def get(self, key: str) -> str | None:
        return self.store.get(key)

    async def set(self, key: str, value: str, ex: int | None = None) -> None:
        self.store[key] = value
        self.ttls[key] = ex


@pytest.fixture
def redis() -> FakeRedis:
    fake = FakeRedis()
    app.state.redis = fake
    return fake


@pytest.fixture
def client(redis: FakeRedis) -> TestClient:
    return TestClient(app)


def _prices(start: float) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "Open": [start, start + 1, start + 2],
            "High": [start, start + 1, start + 2],
            "Low": [start, start + 1, start + 2],
            "Close": [start, start + 1, start + 2],
            "Volume": [1, 1, 1],
            "Dividends": [0.0, 0.0, 0.0],
            "Stock Splits": [0.0, 0.0, 0.0],
        },
        index=pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"]),
    )


class TestReturnsCache:
    def test_returns_key_ignores_order_and_duplicates(self) -> None:
        assert get_returns_cache_key(["NBIX", "IEMG", "IEMG"], Period.MAX) == (
            get_returns_cache_key(["IEMG", "NBIX"], Period.MAX)
        )
        assert get_returns_cache_key(["IEMG"], Period.MAX) != (
            get_returns_cache_key(["IEMG"], Period.TEN_YEAR)
        )

    @patch("src.routes.tickers.provider.fetch_prices_batch")
    def test_repeat_returns_request_never_reaches_yahoo(
        self, mock_fetch: AsyncMock, client: TestClient, redis: FakeRedis
    ) -> None:
        mock_fetch.return_value = {"IEMG": _prices(50), "NBIX": _prices(100)}
        params: dict[str, Any] = {"tickers": ["IEMG", "NBIX"], "period": "5y"}

        first = client.get("/tickers/returns", params=params)
        second = client.get("/tickers/returns", params=params)

        assert first.status_code == second.status_code == 200
        assert first.json() == second.json()
        assert mock_fetch.await_count == 1
        key = get_returns_cache_key(["IEMG", "NBIX"], Period.MAX)
        assert redis.ttls[key] == RETURNS_TTL
        assert redis.ttls["prices:IEMG:5y"] == PRICES_TTL

    @patch("src.routes.tickers.provider.fetch_prices_batch")
    def test_new_ticker_set_reuses_cached_prices(
        self, mock_fetch: AsyncMock, client: TestClient
    ) -> None:
        mock_fetch.return_value = {"IEMG": _prices(50), "NBIX": _prices(100)}
        client.get("/tickers/returns", params={"tickers": ["IEMG", "NBIX"]})

        mock_fetch.reset_mock()
        resp = client.get("/tickers/returns", params={"tickers": ["IEMG"]})

        assert resp.status_code == 200
        mock_fetch.assert_not_awaited()

    @patch("src.routes.tickers.provider.fetch_prices_batch")
    def test_partial_returns_are_not_cached(
        self, mock_fetch: AsyncMock, client: TestClient, redis: FakeRedis
    ) -> None:
        mock_fetch.return_value = {"IEMG": _prices(50)}  # NBIX missing

        resp = client.get("/tickers/returns", params={"tickers": ["IEMG", "NBIX"]})

        assert resp.status_code == 200
        key = get_returns_cache_key(["IEMG", "NBIX"], Period.MAX)
        assert key not in redis.store


class TestInfoAndFundamentalsCache:
    @patch("src.routes.tickers.provider.fetch_info")
    def test_repeat_info_request_never_reaches_yahoo(
        self, mock_info: AsyncMock, client: TestClient
    ) -> None:
        mock_info.return_value = {"sector": "Technology"}

        client.get("/tickers/AAPL/info")
        client.get("/tickers/AAPL/info")

        assert mock_info.await_count == 1

    @patch("src.routes.tickers.provider.fetch_info")
    def test_empty_info_is_not_cached(
        self, mock_info: AsyncMock, client: TestClient, redis: FakeRedis
    ) -> None:
        mock_info.return_value = {}

        client.get("/tickers/AAPL/info")

        assert "info:AAPL" not in redis.store

    @patch("src.routes.tickers.provider.fetch_cashflow")
    @patch("src.routes.tickers.provider.fetch_balance_sheet")
    @patch("src.routes.tickers.provider.fetch_financials")
    @patch("src.routes.tickers.provider.fetch_info")
    def test_empty_fundamentals_are_not_cached(
        self,
        mock_info: AsyncMock,
        mock_fin: AsyncMock,
        mock_bs: AsyncMock,
        mock_cf: AsyncMock,
        client: TestClient,
        redis: FakeRedis,
    ) -> None:
        # The adapter returns empty frames when Yahoo fails or throttles.
        mock_info.return_value = {"quoteType": "EQUITY"}
        mock_fin.return_value = pd.DataFrame()
        mock_bs.return_value = pd.DataFrame()
        mock_cf.return_value = pd.DataFrame()

        client.get("/tickers/AAPL/quality")

        assert "financials:AAPL" not in redis.store
        assert "balance_sheet:AAPL" not in redis.store
        assert "cashflow:AAPL" not in redis.store


class TestScreenerUsesCache:
    @patch("src.routes.tickers.provider.fetch_cashflow")
    @patch("src.routes.tickers.provider.fetch_balance_sheet")
    @patch("src.routes.tickers.provider.fetch_financials")
    @patch("src.routes.tickers.provider.fetch_info")
    async def test_screener_quality_reads_cached_fundamentals(
        self,
        mock_info: AsyncMock,
        mock_fin: AsyncMock,
        mock_bs: AsyncMock,
        mock_cf: AsyncMock,
        redis: FakeRedis,
    ) -> None:
        from src.routes.screener import (
            _fetch_quality_single,  # pyright: ignore[reportPrivateUsage]
        )

        frame = pd.DataFrame({"2024-12-31": [1.0]}, index=["Total Revenue"])
        cached = frame.to_json(orient="split", date_format="iso")
        for prefix in ("financials", "balance_sheet", "cashflow"):
            redis.store[f"{prefix}:NBIX"] = cached
        redis.store["info:NBIX"] = json.dumps({"quoteType": "EQUITY"})

        result = await _fetch_quality_single("NBIX", redis)  # type: ignore[arg-type]

        assert result is not None
        mock_info.assert_not_awaited()
        mock_fin.assert_not_awaited()
        mock_bs.assert_not_awaited()
        mock_cf.assert_not_awaited()
