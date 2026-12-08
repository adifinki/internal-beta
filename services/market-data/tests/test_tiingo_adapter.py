"""TiingoProvider: request shape, mapping to the yfinance frame, failures."""

from datetime import date
from typing import Any

import httpx
import pandas as pd
import pytest

from src.infrastructure.tiingo_adapter import (
    PRICE_COLUMNS,
    TiingoAuthError,
    TiingoError,
    TiingoProvider,
    TiingoRateLimitedError,
    frame_from_tiingo,
    is_tiingo_symbol,
    start_date_for,
    to_tiingo_symbol,
)
from src.models import Price


def _row(day: str, close: float, **extra: Any) -> dict[str, Any]:
    row: dict[str, Any] = {
        "date": f"{day}T00:00:00.000Z",
        "open": close * 2,
        "high": close * 2,
        "low": close * 2,
        "close": close * 2,
        "volume": 500,
        "adjOpen": close - 1,
        "adjHigh": close + 1,
        "adjLow": close - 2,
        "adjClose": close,
        "adjVolume": 1000.4,
        "divCash": 0.0,
        "splitFactor": 1.0,
    }
    row.update(extra)
    return row


ROWS = [
    _row("2024-01-02", 100.0),
    _row("2024-01-03", 101.0, divCash=0.5),
    _row("2024-01-04", 102.0, splitFactor=2.0),
]


def _provider(handler: Any) -> TiingoProvider:
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return TiingoProvider("test-key", client=client)


class TestSymbols:
    @pytest.mark.parametrize("t", ["AAPL", "iemg", "NBIX", "BRK.B", "BF-B", "SPY"])
    def test_us_symbols(self, t: str) -> None:
        assert is_tiingo_symbol(t)

    @pytest.mark.parametrize(
        "t", ["1159094", "TEVA.TA", "VOD.L", "ASML.AS", "", "TOOLONG"]
    )
    def test_non_us_symbols(self, t: str) -> None:
        assert not is_tiingo_symbol(t)

    def test_share_class_uses_hyphen(self) -> None:
        assert to_tiingo_symbol("brk.b") == "BRK-B"

    def test_start_date(self) -> None:
        assert start_date_for("1y", date(2026, 12, 8)) == date(2025, 12, 7)


class TestFrame:
    def test_yfinance_shape(self) -> None:
        df = frame_from_tiingo(ROWS)
        assert list(df.columns) == PRICE_COLUMNS
        assert str(df.index.tz) == "America/New_York"
        assert df.index[0] == pd.Timestamp("2024-01-02", tz="America/New_York")
        assert df["Close"].tolist() == [100.0, 101.0, 102.0]  # adjusted
        assert df["Open"].iloc[0] == 99.0
        assert df["Volume"].tolist() == [1000, 1000, 1000]
        assert df["Dividends"].tolist() == [0.0, 0.5, 0.0]
        assert df["Stock Splits"].tolist() == [0.0, 0.0, 2.0]

    def test_records_validate_as_price(self) -> None:
        df = frame_from_tiingo(ROWS)
        records = df.to_dict(orient="records")  # pyright: ignore[reportUnknownMemberType]
        prices = Price.from_yfinance(records)  # pyright: ignore[reportArgumentType]
        assert prices[-1].close == 102.0

    def test_short_periods_keep_last_trading_days(self) -> None:
        assert len(frame_from_tiingo(ROWS, "1d")) == 1
        assert frame_from_tiingo(ROWS, "1d")["Close"].iloc[0] == 102.0

    def test_empty(self) -> None:
        assert frame_from_tiingo([]).empty


class TestFetch:
    async def test_request_shape(self) -> None:
        seen: list[httpx.Request] = []

        def handler(request: httpx.Request) -> httpx.Response:
            seen.append(request)
            return httpx.Response(200, json=ROWS)

        df = await _provider(handler).fetch_prices("brk.b", "1y")
        assert len(df) == 3
        req = seen[0]
        assert req.url.path == "/tiingo/daily/BRK-B/prices"
        assert "startDate" in req.url.params
        assert "token" not in req.url.params  # key only in the header
        assert req.headers["Authorization"] == "Token test-key"

    async def test_unknown_ticker_is_empty(self) -> None:
        provider = _provider(
            lambda r: httpx.Response(404, json={"detail": "not found"})
        )
        assert (await provider.fetch_prices("ZZZZ")).empty

    async def test_rate_limit_raises_and_cools_down(self) -> None:
        calls: list[int] = []

        def handler(request: httpx.Request) -> httpx.Response:
            calls.append(1)
            return httpx.Response(429, text="Too many requests")

        provider = _provider(handler)
        with pytest.raises(TiingoRateLimitedError):
            await provider.fetch_prices("AAPL")
        assert not provider.available()
        with pytest.raises(TiingoRateLimitedError):
            await provider.fetch_prices("MSFT")
        assert len(calls) == 1  # second call skipped during cooldown

    async def test_quota_detail_with_200(self) -> None:
        provider = _provider(
            lambda r: httpx.Response(
                200, json={"detail": "Error: hourly request limit reached"}
            )
        )
        with pytest.raises(TiingoRateLimitedError):
            await provider.fetch_prices("AAPL")

    async def test_bad_key(self) -> None:
        provider = _provider(
            lambda r: httpx.Response(401, json={"detail": "Invalid token"})
        )
        with pytest.raises(TiingoAuthError):
            await provider.fetch_prices("AAPL")
        assert not provider.available()

    async def test_server_error(self) -> None:
        provider = _provider(lambda r: httpx.Response(502))
        with pytest.raises(TiingoError):
            await provider.fetch_prices("AAPL")
        assert provider.available()

    async def test_network_error(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError("boom")

        with pytest.raises(TiingoError):
            await _provider(handler).fetch_prices("AAPL")


class TestBatch:
    async def test_leaves_out_failures_and_unknowns(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            if "AAPL" in request.url.path:
                return httpx.Response(200, json=ROWS)
            if "ZZZZ" in request.url.path:
                return httpx.Response(404)
            return httpx.Response(500)

        out = await _provider(handler).fetch_prices_batch(["AAPL", "ZZZZ", "MSFT"])
        assert list(out) == ["AAPL"]

    async def test_empty(self) -> None:
        assert (
            await _provider(lambda r: httpx.Response(500)).fetch_prices_batch([]) == {}
        )
