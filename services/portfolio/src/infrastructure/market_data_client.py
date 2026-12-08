import asyncio
from typing import Any

import httpx
import pandas as pd

from src.schemas.funds_schemas import FundCategory, IsraeliFundsSnapshot

DEFAULT_RETRY_AFTER = 60  # seconds, when market-data sends no Retry-After
USD_ILS_TICKER = "ILS=X"  # Yahoo: NIS per USD


class MarketDataBusyError(Exception):
    """market-data answered 503/429: a data provider (Yahoo, data.gov.il) is
    throttling or down. Transient; the app answers 503 + Retry-After."""

    def __init__(self, retry_after: int = DEFAULT_RETRY_AFTER) -> None:
        super().__init__(f"Market data provider busy; retry after {retry_after}s")
        self.retry_after = retry_after


def _raise_for_status(res: httpx.Response) -> None:
    if res.status_code in (429, 503):
        raw = res.headers.get("Retry-After", "")
        retry_after = int(raw) if raw.isdigit() else DEFAULT_RETRY_AFTER
        raise MarketDataBusyError(retry_after)
    res.raise_for_status()


def prices_from_info(
    tickers: list[str],
    info_by_ticker: dict[str, dict[str, Any]],
) -> dict[str, float]:
    """Extract current prices from yfinance info dicts."""
    prices: dict[str, float] = {}
    for t in tickers:
        info = info_by_ticker.get(t, {})
        p = (
            info.get("currentPrice")
            or info.get("regularMarketPrice")
            or info.get("navPrice")
            or info.get("previousClose")
        )
        if p is not None:
            prices[t] = float(p)
    return prices


async def fetch_returns(
    client: httpx.AsyncClient,
    tickers: list[str],
    period: str,
) -> pd.DataFrame:
    res = await client.get(
        "/tickers/returns",
        params={"tickers": tickers, "period": period},
        timeout=120.0,
    )
    _raise_for_status(res)

    # Response shape: {ticker: {date_iso: return_value}}
    # pd.DataFrame(data) reconstructs: columns=tickers, index=date strings.
    data: dict[str, dict[str, float]] = res.json()

    # Validate we got data back
    if not data:
        return pd.DataFrame()

    # Only include tickers that have data
    valid_data = {ticker: values for ticker, values in data.items() if values}
    if not valid_data:
        return pd.DataFrame()

    return pd.DataFrame(valid_data)


async def fetch_ticker_info(
    client: httpx.AsyncClient,
    ticker: str,
) -> dict[str, Any]:
    """Call GET /tickers/{ticker}/info on market-data-service."""
    res = await client.get(f"/tickers/{ticker}/info", timeout=30.0)
    _raise_for_status(res)
    return res.json()  # type: ignore[no-any-return]


async def fetch_ticker_quality(
    client: httpx.AsyncClient,
    ticker: str,
) -> dict[str, Any]:
    """Call GET /tickers/{ticker}/quality on market-data-service."""
    res = await client.get(f"/tickers/{ticker}/quality", timeout=30.0)
    _raise_for_status(res)
    return res.json()  # type: ignore[no-any-return]


async def fetch_info_batch(
    client: httpx.AsyncClient,
    tickers: list[str],
) -> dict[str, dict[str, Any]]:
    """Fetch info for multiple tickers in parallel via market-data-service.

    A ticker market-data cannot describe is left out; a provider throttle is
    raised, so callers answer 503 instead of a result missing tickers."""
    tasks = [fetch_ticker_info(client, t) for t in tickers]
    results = await asyncio.gather(*tasks, return_exceptions=True)
    out: dict[str, dict[str, Any]] = {}
    for ticker, result in zip(tickers, results, strict=True):
        if isinstance(result, MarketDataBusyError):
            raise result
        if not isinstance(result, BaseException):
            out[ticker] = result
    return out


async def fetch_quality_batch(
    client: httpx.AsyncClient,
    tickers: list[str],
) -> dict[str, dict[str, Any]]:
    """Fetch quality scores for multiple tickers in parallel via market-data-service."""
    tasks = [fetch_ticker_quality(client, t) for t in tickers]
    results = await asyncio.gather(*tasks, return_exceptions=True)
    out: dict[str, dict[str, Any]] = {}
    for ticker, result in zip(tickers, results, strict=True):
        if not isinstance(result, BaseException):
            out[ticker] = result
    return out


async def fetch_funds(
    client: httpx.AsyncClient,
    category: FundCategory,
) -> IsraeliFundsSnapshot:
    """Call GET /funds/{category}: Gemel-Net / Pensia-Net fund tracks."""
    res = await client.get(f"/funds/{category}", timeout=60.0)
    _raise_for_status(res)
    return IsraeliFundsSnapshot.model_validate(res.json())
