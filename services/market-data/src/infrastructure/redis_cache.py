# Cache-aside helper: get(key) / set(key, value, ttl)
#
# Every Yahoo-backed result is cached here so repeat screens and analyses are
# served from Redis instead of hitting Yahoo (which rate-limits bursts).

from typing import cast

from redis.asyncio import Redis

from src.models import Period

DEFAULT_TTL = 86400  # 24 hours — default for derived results
# Daily bars only change once per trading day, so a few hours is fresh enough
# and keeps repeat screens (prices, then returns over 5y and 10y) off Yahoo.
PRICES_TTL = 43200  # 12 hours — OHLCV per ticker and period
RETURNS_TTL = PRICES_TTL  # returns are derived from cached prices
FUNDAMENTALS_TTL = (
    604800  # 7 days — financials, balance sheet, cashflow (change quarterly)
)
INFO_TTL = 172800  # 48 hours — company info
SEARCH_TTL = 300  # 5 minutes — search results


async def cache_get(redis: Redis, key: str) -> str | None:
    return cast(str | None, await redis.get(key))


async def cache_set(redis: Redis, key: str, value: str, ttl: int = DEFAULT_TTL) -> None:
    await redis.set(key, value, ex=ttl)


def get_prices_cache_key(ticker: str, period: Period) -> str:
    return f"prices:{ticker}:{period}"


def get_returns_cache_key(tickers: list[str], period: Period) -> str:
    """Key for a returns matrix: the same ticker set in any order shares a key."""
    return f"returns:{period}:{','.join(sorted(set(tickers)))}"


def get_info_cache_key(ticker: str) -> str:
    return f"info:{ticker}"


def get_financials_cache_key(ticker: str) -> str:
    return f"financials:{ticker}"


def get_balance_sheet_cache_key(ticker: str) -> str:
    return f"balance_sheet:{ticker}"


def get_cashflow_cache_key(ticker: str) -> str:
    return f"cashflow:{ticker}"


def get_quality_cache_key(ticker: str) -> str:
    return f"quality:{ticker}"


def get_search_cache_key(q: str, limit: int) -> str:
    return f"search:{q.lower().strip()}:{limit}"

# Israeli savings funds (Gemel-Net / Pensia-Net): monthly reports, so half a
# day is fresh. The stale copy is served when data.gov.il is down.
IL_FUNDS_TTL = 43200  # 12 hours
IL_FUNDS_STALE_TTL = 14 * 86400  # 14 days


def get_il_funds_cache_key(category: str) -> str:
    return f"il_funds:v1:{category}"


def get_il_funds_stale_cache_key(category: str) -> str:
    return f"il_funds:v1:{category}:stale"
