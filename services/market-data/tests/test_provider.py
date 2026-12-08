"""The service talks to market data through the MarketDataProvider interface."""

from src.infrastructure.provider import (
    MarketDataProvider,
    build_provider,
    market_data_provider,
)
from src.infrastructure.yfinance_adapter import YahooProvider
from src.routes import tickers


def test_yahoo_provider_satisfies_interface() -> None:
    provider: MarketDataProvider = YahooProvider()
    assert provider.name == "yahoo"


def test_routes_use_the_shared_provider() -> None:
    assert tickers.provider is market_data_provider


def test_default_provider_is_yahoo() -> None:
    assert build_provider().name == "yahoo"
