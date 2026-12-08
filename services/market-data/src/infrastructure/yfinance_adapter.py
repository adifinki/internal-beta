# fetch_prices(ticker, period) — asyncio.to_thread wrapper around yfinance
# fetch_prices_batch(tickers, period) — fetch_prices for N tickers concurrently
# fetch_ticker_info(ticker) — sector, industry, market cap
#
# Rate-limit resilience:
#   - Every Yahoo call goes through one process-wide YahooThrottle: at most
#     MAX_CONCURRENT in flight, starts spaced with jitter, and a shared cooldown
#     after Yahoo throttles any call (see yahoo_throttle.py)
#   - All fetchers retry up to 3 times with full-jitter exponential backoff
#   - When retries are exhausted on a rate limit, YahooRateLimitedError is raised
#     (never an empty result), so the API can answer 503 + Retry-After
#   - While a long cooldown is running, calls fail fast with that error instead
#     of queueing behind it

import asyncio
import logging
import math
import random
from typing import Any, cast

import pandas as pd
import yfinance as yf

from src.infrastructure.yahoo_throttle import YahooThrottle

logger = logging.getLogger(__name__)

_RATE_LIMIT_SIGNALS = {
    "429",
    "too many",
    "rate limit",
    "rate-limit",
    "exceeded",
    "blocked",
}


# How long clients should wait before retrying after Yahoo throttled us.
RATE_LIMIT_RETRY_AFTER = 60  # seconds


class YahooRateLimitedError(Exception):
    """Yahoo kept throttling us after every retry.

    ``partial`` holds whatever a batch fetch did get, so callers can cache it.
    """

    def __init__(
        self,
        label: str,
        retry_after: int = RATE_LIMIT_RETRY_AFTER,
        partial: dict[str, pd.DataFrame] | None = None,
    ) -> None:
        super().__init__(f"Yahoo Finance rate limit for '{label}'")
        self.label = label
        self.retry_after = retry_after
        self.partial: dict[str, pd.DataFrame] = partial or {}


def _is_rate_limited(exc: Exception) -> bool:
    msg = str(exc).lower()
    return any(sig in msg for sig in _RATE_LIMIT_SIGNALS)


# Backoff after a 429: full jitter, ceiling doubles per attempt (1-2s, then 1-4s).
_BACKOFF_BASE = 1.0
# After the last retry still hits a rate limit, every caller pauses this long.
EXHAUSTED_COOLDOWN = 30.0
# While the shared cooldown has longer than this left, fail fast instead of
# queueing (the caller gets 503 + Retry-After).
MAX_COOLDOWN_WAIT = 10.0

_throttle = YahooThrottle()


async def _with_retry(coro_fn, label: str, max_attempts: int = 3):
    """Run a Yahoo call through the shared throttle, retrying on rate limits.

    A rate limit on any call starts a shared cooldown, so concurrent callers
    back off together instead of each hammering Yahoo on its own schedule.
    """
    for attempt in range(max_attempts):
        remaining = _throttle.cooldown_remaining()
        if remaining > MAX_COOLDOWN_WAIT:
            raise YahooRateLimitedError(label, retry_after=math.ceil(remaining))
        try:
            async with _throttle.slot():
                return await coro_fn()
        except Exception as exc:
            if _is_rate_limited(exc) and attempt < max_attempts - 1:
                wait = random.uniform(_BACKOFF_BASE, _BACKOFF_BASE * 2 ** (attempt + 1))
                logger.warning(
                    "Rate limited for '%s', retry %d/%d after %.1fs",
                    label,
                    attempt + 1,
                    max_attempts,
                    wait,
                )
                # The next attempt waits for this in _throttle.slot(), and so
                # does every other caller.
                _throttle.note_rate_limited(wait)
            elif attempt < max_attempts - 1:
                # Non-rate-limit error — shorter retry delay
                await asyncio.sleep(0.5)
            else:
                logger.warning("All retries exhausted for '%s': %s", label, exc)
                if _is_rate_limited(exc):
                    _throttle.note_rate_limited(EXHAUSTED_COOLDOWN)
                    raise YahooRateLimitedError(label) from exc
                raise
    raise RuntimeError(f"Unreachable: retry loop exited without return for {label}")


def _normalize(ticker: str) -> str:
    """Convert user-facing ticker notation to yfinance format.

    Rules applied in order:
    1. Purely numeric tickers (e.g. 1159094, 1159169) → append .TA suffix for
       Tel Aviv Stock Exchange (TASE). No major exchange outside Israel uses
       pure numeric ticker codes.
    2. Dot-notation class shares (BRK.B, BF.B) → replace . with - since yfinance
       uses hyphens for share classes.
    """
    t = ticker.strip()
    if t.isdigit():
        return f"{t}.TA"
    return t.replace(".", "-")


async def fetch_prices(ticker: str, period: str = "5y") -> pd.DataFrame:
    normalized = _normalize(ticker)
    ticker_obj = yf.Ticker(normalized)

    async def _fetch() -> pd.DataFrame:
        df: pd.DataFrame = await asyncio.to_thread(ticker_obj.history, period=period)  # pyright: ignore[reportUnknownMemberType, reportUnknownArgumentType]
        return df

    try:
        df = await _with_retry(_fetch, ticker)
    except YahooRateLimitedError:
        raise
    except Exception:
        return pd.DataFrame()

    if df.empty:
        logger.warning(
            "No price data returned for ticker '%s' — it may be invalid or delisted",
            ticker,
        )
    return df


async def fetch_prices_batch(
    tickers: list[str], period: str = "5y"
) -> dict[str, pd.DataFrame]:
    """Fetch prices for multiple tickers using individual Ticker().history() calls.

    Uses asyncio.gather for concurrency. Each call has exponential backoff
    via fetch_prices. If any ticker stays rate-limited, raises
    YahooRateLimitedError carrying the tickers that did succeed. Consistent column structure (Open/High/Low/Close/Volume/
    Dividends/Stock Splits) matches what Price.from_yfinance() expects.
    """
    if not tickers:
        return {}

    tasks = [fetch_prices(t, period) for t in tickers]
    results: list[pd.DataFrame | BaseException] = await asyncio.gather(
        *tasks, return_exceptions=True
    )

    prices: dict[str, pd.DataFrame] = {}
    throttled: list[str] = []
    for ticker, result in zip(tickers, results, strict=True):
        if isinstance(result, YahooRateLimitedError):
            throttled.append(ticker)
        elif isinstance(result, BaseException):
            logger.warning("Failed to fetch prices for '%s': %s", ticker, result)
        elif isinstance(result, pd.DataFrame) and not result.empty:
            prices[ticker] = result

    if throttled:
        raise YahooRateLimitedError(",".join(throttled), partial=prices)
    return prices


async def fetch_ticker_info(ticker: str) -> dict[str, Any]:
    normalized = _normalize(ticker)
    ticker_obj = yf.Ticker(normalized)

    async def _fetch() -> dict[str, Any]:
        return cast(
            dict[str, Any],
            await asyncio.to_thread(ticker_obj.get_info),  # pyright: ignore[reportUnknownMemberType, reportUnknownArgumentType]
        )

    info: Any = await _with_retry(_fetch, f"info:{ticker}")
    # Yahoo sometimes answers `None` instead of an object (seen while throttled)
    return cast(dict[str, Any], info) if isinstance(info, dict) else {}


async def fetch_financials(ticker: str) -> pd.DataFrame:
    """Fetch annual income statement (5 years). Columns = dates, rows = line items."""
    normalized = _normalize(ticker)
    ticker_obj = yf.Ticker(normalized)

    async def _fetch() -> pd.DataFrame:
        return await asyncio.to_thread(lambda: ticker_obj.financials)  # pyright: ignore[reportUnknownMemberType, reportUnknownArgumentType]

    try:
        return await _with_retry(_fetch, f"financials:{ticker}")
    except YahooRateLimitedError:
        raise
    except Exception:
        return pd.DataFrame()


async def fetch_balance_sheet(ticker: str) -> pd.DataFrame:
    """Fetch annual balance sheet (5 years). Columns = dates, rows = line items."""
    normalized = _normalize(ticker)
    ticker_obj = yf.Ticker(normalized)

    async def _fetch() -> pd.DataFrame:
        return await asyncio.to_thread(lambda: ticker_obj.balance_sheet)  # pyright: ignore[reportUnknownMemberType, reportUnknownArgumentType]

    try:
        return await _with_retry(_fetch, f"balance_sheet:{ticker}")
    except YahooRateLimitedError:
        raise
    except Exception:
        return pd.DataFrame()


async def fetch_cashflow(ticker: str) -> pd.DataFrame:
    """Fetch annual cash flow statement (5 years). Columns = dates, rows = line items."""
    normalized = _normalize(ticker)
    ticker_obj = yf.Ticker(normalized)

    async def _fetch() -> pd.DataFrame:
        return await asyncio.to_thread(lambda: ticker_obj.cashflow)  # pyright: ignore[reportUnknownMemberType, reportUnknownArgumentType]

    try:
        return await _with_retry(_fetch, f"cashflow:{ticker}")
    except YahooRateLimitedError:
        raise
    except Exception:
        return pd.DataFrame()


async def fetch_ticker_search(query: str, max_results: int = 5) -> list[dict[str, Any]]:
    """Search Yahoo Finance for tickers matching query.

    Returns a list of dicts with keys: symbol, name, exchange, type.
    Returns [] on any error — callers should treat empty as "no results".
    """

    def _search() -> list[dict[str, Any]]:
        results = yf.Search(query, max_results=max_results).quotes
        return [
            {
                "symbol": r.get("symbol", ""),
                "name": r.get("shortname") or r.get("longname") or "",
                "exchange": r.get("exchDisp", ""),
                "type": r.get("quoteType", ""),
            }
            for r in results
            if r.get("symbol")
        ]

    if _throttle.cooldown_remaining() > MAX_COOLDOWN_WAIT:
        return []  # Yahoo is throttling us; search is best-effort
    try:
        async with _throttle.slot():
            return await asyncio.to_thread(_search)
    except Exception as exc:
        logger.warning("Ticker search failed for query '%s': %s", query, exc)
        return []


class YahooProvider:
    """MarketDataProvider backed by Yahoo Finance (yfinance). No key needed."""

    name = "yahoo"

    async def fetch_prices(self, ticker: str, period: str = "5y") -> pd.DataFrame:
        return await fetch_prices(ticker, period)

    async def fetch_prices_batch(
        self, tickers: list[str], period: str = "5y"
    ) -> dict[str, pd.DataFrame]:
        return await fetch_prices_batch(tickers, period)

    async def fetch_info(self, ticker: str) -> dict[str, Any]:
        return await fetch_ticker_info(ticker)

    async def fetch_financials(self, ticker: str) -> pd.DataFrame:
        return await fetch_financials(ticker)

    async def fetch_balance_sheet(self, ticker: str) -> pd.DataFrame:
        return await fetch_balance_sheet(ticker)

    async def fetch_cashflow(self, ticker: str) -> pd.DataFrame:
        return await fetch_cashflow(ticker)

    async def search(self, query: str, max_results: int = 5) -> list[dict[str, Any]]:
        return await fetch_ticker_search(query, max_results=max_results)
