# MarketDataProvider: the interface every market data source implements.
#
# Routes talk to `market_data_provider` only, never to a vendor adapter, so a
# source can be swapped or combined (e.g. Tiingo for US prices with Yahoo as
# fallback) without touching the routes or the Redis cache in front of them.

from typing import Any, Protocol

import pandas as pd

from src.infrastructure.yfinance_adapter import YahooProvider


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


def build_provider() -> MarketDataProvider:
    """Build the provider the service uses."""
    return YahooProvider()


market_data_provider: MarketDataProvider = build_provider()
