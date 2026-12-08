# TiingoProvider: daily prices for US stocks, ETFs and mutual funds from Tiingo.
#
# Free personal plan: 1,000 requests/day, 50/hour, 30+ years of adjusted daily
# history. Only prices come from here; info, statements, search and non-US
# tickers stay on Yahoo (see provider.py for routing and fallback).
#
# Frames are mapped to the yfinance `.history()` shape (adjusted OHLC, Volume,
# Dividends, Stock Splits, index at midnight America/New_York) so the cache,
# Price.from_yfinance and compute_returns treat both sources the same.
#
# Failures never raise to callers of fetch_prices_batch: tickers Tiingo could
# not serve are left out, and the caller falls back to Yahoo for them. After a
# 429 or an auth error Tiingo is skipped for a cooldown instead of burning the
# hourly quota.

import asyncio
import logging
import re
import time
from datetime import date, timedelta
from typing import Any, cast

import httpx
import pandas as pd

logger = logging.getLogger(__name__)

TIINGO_BASE_URL = "https://api.tiingo.com"
TIINGO_TIMEOUT = 10.0  # seconds per request
MAX_CONCURRENT = 4
RATE_LIMIT_COOLDOWN = 15 * 60.0  # free plan quota is hourly
AUTH_ERROR_COOLDOWN = 60 * 60.0  # bad or missing key: stop asking for a while

# Calendar days to request per yfinance period, and how many trading rows to
# keep for the short periods (yfinance "5d" = last 5 trading days).
_PERIOD_DAYS = {
    "1d": 7,
    "5d": 14,
    "1mo": 31,
    "1y": 366,
    "5y": 5 * 366,
    "10y": 10 * 366,
}
_PERIOD_TAIL_ROWS = {"1d": 1, "5d": 5}

# US symbols Tiingo knows: 1-5 letters, optionally a share class (BRK.B, BF-B).
# Numeric TASE securities and exchange-suffixed tickers (VOD.L, ASML.AS) are
# not Tiingo's and go straight to Yahoo.
_US_SYMBOL = re.compile(r"^[A-Z]{1,5}([.-][A-C])?$")

PRICE_COLUMNS = ["Open", "High", "Low", "Close", "Volume", "Dividends", "Stock Splits"]


class TiingoError(Exception):
    """Tiingo could not answer (network, 5xx, auth, rate limit, bad payload)."""


class TiingoRateLimitedError(TiingoError):
    pass


class TiingoAuthError(TiingoError):
    pass


def is_tiingo_symbol(ticker: str) -> bool:
    """True when the ticker looks like a US listing Tiingo can price."""
    return bool(_US_SYMBOL.match(ticker.strip().upper()))


def to_tiingo_symbol(ticker: str) -> str:
    """Tiingo writes share classes with a hyphen: BRK.B -> BRK-B."""
    return ticker.strip().upper().replace(".", "-")


def start_date_for(period: str, today: date | None = None) -> date:
    days = _PERIOD_DAYS.get(period, _PERIOD_DAYS["5y"])
    return (today or date.today()) - timedelta(days=days)


def frame_from_tiingo(rows: list[dict[str, Any]], period: str = "5y") -> pd.DataFrame:
    """Map Tiingo daily rows to the yfinance `.history()` frame."""
    if not rows:
        return pd.DataFrame(columns=PRICE_COLUMNS)

    days = [str(r["date"])[:10] for r in rows]
    index = pd.DatetimeIndex(days, name="Date").tz_localize(  # pyright: ignore[reportUnknownMemberType]
        "America/New_York"
    )

    def col(key: str, fallback: str) -> list[float]:
        return [float(r.get(key, r.get(fallback)) or 0.0) for r in rows]

    splits = [float(r.get("splitFactor") or 1.0) for r in rows]
    df = pd.DataFrame(
        {
            "Open": col("adjOpen", "open"),
            "High": col("adjHigh", "high"),
            "Low": col("adjLow", "low"),
            "Close": col("adjClose", "close"),
            "Volume": [int(round(v)) for v in col("adjVolume", "volume")],
            "Dividends": [float(r.get("divCash") or 0.0) for r in rows],
            # yfinance reports 0.0 on days without a split, Tiingo 1.0
            "Stock Splits": [0.0 if s == 1.0 else s for s in splits],
        },
        index=index,
    ).sort_index()

    tail = _PERIOD_TAIL_ROWS.get(period)
    return df.tail(tail) if tail else df


class TiingoProvider:
    """Daily prices from Tiingo's end-of-day API."""

    name = "tiingo"

    def __init__(
        self,
        api_key: str,
        client: httpx.AsyncClient | None = None,
        base_url: str = TIINGO_BASE_URL,
    ) -> None:
        self._api_key = api_key
        self._base_url = base_url.rstrip("/")
        self._client = client
        self._semaphore = asyncio.Semaphore(MAX_CONCURRENT)
        self._skip_until = 0.0

    def available(self) -> bool:
        """False while cooling down after a rate limit or auth error."""
        return time.monotonic() >= self._skip_until

    def _cool_down(self, seconds: float) -> None:
        self._skip_until = max(self._skip_until, time.monotonic() + seconds)

    def _http(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(timeout=TIINGO_TIMEOUT)
        return self._client

    async def fetch_prices(self, ticker: str, period: str = "5y") -> pd.DataFrame:
        """Prices for one ticker. Empty frame if Tiingo does not know it.

        Raises TiingoError when Tiingo could not answer.
        """
        if not self.available():
            raise TiingoRateLimitedError(f"Tiingo cooling down, skipped '{ticker}'")

        url = f"{self._base_url}/tiingo/daily/{to_tiingo_symbol(ticker)}/prices"
        params = {"startDate": start_date_for(period).isoformat()}
        headers = {
            # Header, not the query string, so the key never lands in URL logs
            "Authorization": f"Token {self._api_key}",
            "Content-Type": "application/json",
        }
        try:
            async with self._semaphore:
                resp = await self._http().get(url, params=params, headers=headers)
        except httpx.HTTPError as exc:
            raise TiingoError(f"Tiingo request failed for '{ticker}': {exc}") from exc

        if resp.status_code == 404:
            return pd.DataFrame(columns=PRICE_COLUMNS)
        if resp.status_code == 429:
            self._cool_down(RATE_LIMIT_COOLDOWN)
            raise TiingoRateLimitedError(f"Tiingo rate limit for '{ticker}'")
        if resp.status_code in (401, 403):
            self._cool_down(AUTH_ERROR_COOLDOWN)
            raise TiingoAuthError(f"Tiingo rejected the API key ({resp.status_code})")
        if resp.status_code != 200:
            raise TiingoError(f"Tiingo answered {resp.status_code} for '{ticker}'")

        try:
            payload: Any = resp.json()
        except ValueError as exc:
            raise TiingoError(f"Tiingo sent invalid JSON for '{ticker}'") from exc
        if not isinstance(payload, list):
            # Tiingo reports some errors (e.g. quota) as 200 + {"detail": ...}
            detail = str(cast(dict[str, Any], payload).get("detail", payload))
            if "limit" in detail.lower():
                self._cool_down(RATE_LIMIT_COOLDOWN)
                raise TiingoRateLimitedError(f"Tiingo rate limit: {detail}")
            raise TiingoError(f"Tiingo error for '{ticker}': {detail}")

        try:
            return frame_from_tiingo(cast(list[dict[str, Any]], payload), period)
        except (KeyError, TypeError, ValueError) as exc:
            raise TiingoError(f"Unexpected Tiingo payload for '{ticker}'") from exc

    async def fetch_prices_batch(
        self, tickers: list[str], period: str = "5y"
    ) -> dict[str, pd.DataFrame]:
        """Prices for the tickers Tiingo could serve; the rest are left out."""
        if not tickers:
            return {}
        results: list[pd.DataFrame | BaseException] = await asyncio.gather(
            *[self.fetch_prices(t, period) for t in tickers], return_exceptions=True
        )
        prices: dict[str, pd.DataFrame] = {}
        for ticker, result in zip(tickers, results, strict=True):
            if isinstance(result, BaseException):
                logger.warning("Tiingo prices failed for '%s': %s", ticker, result)
            elif not result.empty:
                prices[ticker] = result
        return prices

    async def aclose(self) -> None:
        if self._client is not None:
            await self._client.aclose()
