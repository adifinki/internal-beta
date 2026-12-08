"""Throttled path: market-data answers 503 + Retry-After when Yahoo throttles.

risk must pass that on as a 503 with a clear message and Retry-After, not
crash with a 500 (batch-beta) or answer 502 (analyze-candidate).
"""

import json
from typing import Any
from unittest.mock import AsyncMock

import httpx
import pytest
from fastapi.testclient import TestClient

from src.infrastructure.market_data_client import (
    DEFAULT_RETRY_AFTER,
    MarketDataBusyError,
    fetch_returns,
)
from src.main import app

PORTFOLIO = [{"ticker": "IEMG", "shares": 10}]


def _busy_market_data(request: httpx.Request) -> httpx.Response:
    """market-data while Yahoo throttles: every returns call is a 503."""
    if request.url.path == "/tickers/returns":
        return httpx.Response(
            503,
            headers={"Retry-After": "45"},
            json={"detail": "Data provider busy", "code": "data_provider_busy"},
        )
    if request.url.path.endswith("/info"):
        return httpx.Response(200, json={"currentPrice": 50.0, "sector": "ETF"})
    return httpx.Response(200, json={})


@pytest.fixture
def client() -> TestClient:
    app.state.market_data_client = httpx.AsyncClient(
        base_url="http://market-data", transport=httpx.MockTransport(_busy_market_data)
    )
    redis = AsyncMock()
    redis.get = AsyncMock(return_value=None)
    app.state.redis = redis
    # No `with`: skip the lifespan, which would open real clients
    return TestClient(app, raise_server_exceptions=False)


def _assert_busy(resp: httpx.Response) -> None:
    assert resp.status_code == 503
    assert resp.headers["Retry-After"] == "45"
    body: dict[str, Any] = resp.json()
    assert body["code"] == "data_provider_busy"
    assert body["detail"] == "Data provider busy, try again in a minute."


class TestClientMapping:
    async def test_503_raises_busy_with_retry_after(self) -> None:
        async with httpx.AsyncClient(
            base_url="http://md", transport=httpx.MockTransport(_busy_market_data)
        ) as md:
            with pytest.raises(MarketDataBusyError) as info:
                await fetch_returns(md, ["IEMG"], "5y")
        assert info.value.retry_after == 45

    async def test_429_without_header_uses_default(self) -> None:
        transport = httpx.MockTransport(lambda _req: httpx.Response(429))
        async with httpx.AsyncClient(base_url="http://md", transport=transport) as md:
            with pytest.raises(MarketDataBusyError) as info:
                await fetch_returns(md, ["IEMG"], "5y")
        assert info.value.retry_after == DEFAULT_RETRY_AFTER

    async def test_other_errors_still_raise_http_status_error(self) -> None:
        transport = httpx.MockTransport(lambda _req: httpx.Response(400))
        async with httpx.AsyncClient(base_url="http://md", transport=transport) as md:
            with pytest.raises(httpx.HTTPStatusError):
                await fetch_returns(md, ["IEMG"], "5y")


class TestRoutes:
    def test_batch_beta_answers_503_not_500(self, client: TestClient) -> None:
        resp = client.post(
            "/risk/batch-beta",
            json={"portfolio": PORTFOLIO, "candidates": ["NBIX"], "period": "5y"},
        )
        _assert_busy(resp)

    def test_analyze_candidate_answers_503_not_502(self, client: TestClient) -> None:
        resp = client.post(
            "/risk/analyze-candidate",
            json={"portfolio": PORTFOLIO, "candidate": {"ticker": "NBIX"}},
        )
        _assert_busy(resp)

    def test_analyze_portfolio_answers_503(self, client: TestClient) -> None:
        resp = client.post("/risk/analyze-portfolio", json={"portfolio": PORTFOLIO})
        _assert_busy(resp)

    def test_batch_beta_busy_on_candidate_batch_is_not_swallowed(self) -> None:
        """Portfolio returns load, then the candidate batch is throttled."""
        calls = {"n": 0}

        def market_data(request: httpx.Request) -> httpx.Response:
            if request.url.path == "/tickers/returns":
                calls["n"] += 1
                if calls["n"] == 1:
                    returns = {"IEMG": {"2024-01-02": 0.01, "2024-01-03": -0.01}}
                    return httpx.Response(200, content=json.dumps(returns))
                return httpx.Response(503, headers={"Retry-After": "45"})
            return httpx.Response(200, json={"currentPrice": 50.0})

        app.state.market_data_client = httpx.AsyncClient(
            base_url="http://md", transport=httpx.MockTransport(market_data)
        )
        resp = TestClient(app, raise_server_exceptions=False).post(
            "/risk/batch-beta",
            json={"portfolio": PORTFOLIO, "candidates": ["NBIX"]},
        )

        _assert_busy(resp)
        assert calls["n"] == 2
