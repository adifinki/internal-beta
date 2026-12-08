# MarketDataProvider: the interface every market data source implements.
#
# Routes talk to `market_data_provider` only, never to a vendor adapter, so a
# source can be swapped or combined without touching the routes or the Redis
# cache in front of them.
#
# Routing (see FallbackProvider):
#   - Daily prices for US symbols: Tiingo first, Yahoo for anything Tiingo
#     misses (unknown symbol, error, rate limit, cooldown).
#   - TASE (numeric / .TA), other non-US tickers, info, statements, search and
#     the screener: Yahoo.
#   - No TIINGO_API_KEY: Yahoo only, exactly as before.

import logging
from typing import Any, Protocol

import pandas as pd
from pydantic_settings import BaseSettings, SettingsConfigDict

from src.infrastructure.tiingo_adapter import (
    TiingoError,
    TiingoProvider,
    is_tiingo_symbol,
)
from src.infrastructure.yfinance_adapter import YahooProvider, YahooRateLimitedError

logger = logging.getLogger(__name__)


class MarketDataProvider(Protocol):
    """A source of prices, ticker info, financial statements and search.

    Price frames use the yfinance `.history()` shape: a date index and the
    columns Open/High/Low/Close/Volume/Dividends/Stock Splits, which is what
    `Price.from_yfinance` and `compute_returns` expect. Fetchers return an
    empty frame (or leave the ticker out of a batch) when there is no data,
    and raise YahooRateLimitedError when the source keeps throttling.
    """

    name: str

    async def fetch_prices(self, ticker: str, period: str = "5y") -> pd.DataFrame: ...

    async def fetch_prices_batch(
        self, tickers: list[str], period: str = "5y"
    ) -> dict[str, pd.DataFrame]: ...

    async def fetch_info(self, ticker: str) -> dict[str, Any]: ...

    async def fetch_financials(self, ticker: str) -> pd.DataFrame: ...

    async def fetch_balance_sheet(self, ticker: str) -> pd.DataFrame: ...

    async def fetch_cashflow(self, ticker: str) -> pd.DataFrame: ...

    async def search(
        self, query: str, max_results: int = 5
    ) -> list[dict[str, Any]]: ...


class FallbackProvider:
    """Tiingo for US daily prices, Yahoo for everything else and as fallback."""

    name = "tiingo+yahoo"

    def __init__(self, primary: TiingoProvider, fallback: YahooProvider) -> None:
        self.primary = primary
        self.fallback = fallback

    def _use_primary(self, ticker: str) -> bool:
        return self.primary.available() and is_tiingo_symbol(ticker)

    async def fetch_prices(self, ticker: str, period: str = "5y") -> pd.DataFrame:
        if self._use_primary(ticker):
            try:
                df = await self.primary.fetch_prices(ticker, period)
                if not df.empty:
                    return df
            except TiingoError as exc:
                logger.warning("Tiingo failed for '%s', using Yahoo: %s", ticker, exc)
        return await self.fallback.fetch_prices(ticker, period)

    async def fetch_prices_batch(
        self, tickers: list[str], period: str = "5y"
    ) -> dict[str, pd.DataFrame]:
        primary_tickers = [t for t in tickers if self._use_primary(t)]
        got: dict[str, pd.DataFrame] = {}
        if primary_tickers:
            got = await self.primary.fetch_prices_batch(primary_tickers, period)
        rest = [t for t in tickers if t not in got]
        if rest:
            if primary_tickers:
                logger.info("Yahoo fallback for prices: %s", ",".join(rest))
            try:
                got.update(await self.fallback.fetch_prices_batch(rest, period))
            except YahooRateLimitedError as exc:
                # Keep Tiingo's answers in the partial result so they are cached
                exc.partial = {**got, **exc.partial}
                raise
        return {t: got[t] for t in tickers if t in got}

    async def fetch_info(self, ticker: str) -> dict[str, Any]:
        return await self.fallback.fetch_info(ticker)

    async def fetch_financials(self, ticker: str) -> pd.DataFrame:
        return await self.fallback.fetch_financials(ticker)

    async def fetch_balance_sheet(self, ticker: str) -> pd.DataFrame:
        return await self.fallback.fetch_balance_sheet(ticker)

    async def fetch_cashflow(self, ticker: str) -> pd.DataFrame:
        return await self.fallback.fetch_cashflow(ticker)

    async def search(self, query: str, max_results: int = 5) -> list[dict[str, Any]]:
        return await self.fallback.search(query, max_results=max_results)

    async def aclose(self) -> None:
        await self.primary.aclose()


class ProviderSettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # From the k8s secret `tiingo` (optional). Empty means Yahoo only.
    tiingo_api_key: str = ""


def build_provider(tiingo_api_key: str | None = None) -> MarketDataProvider:
    """Build the provider the service uses: Tiingo + Yahoo if a key is set."""
    key = (
        tiingo_api_key
        if tiingo_api_key is not None
        else ProviderSettings().tiingo_api_key
    ).strip()
    if not key:
        logger.info("TIINGO_API_KEY not set: all market data from Yahoo")
        return YahooProvider()
    logger.info("Tiingo enabled for US daily prices, Yahoo as fallback")
    return FallbackProvider(TiingoProvider(key), YahooProvider())


market_data_provider: MarketDataProvider = build_provider()
