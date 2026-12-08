# GET /funds/{category} - every track of one Israeli savings-fund category
#   (pension, kupat_gemel_lehashkaa, keren_hishtalmut) with its latest fees,
#   returns and exposures, from the Ministry of Finance's Gemel-Net and
#   Pensia-Net open data.
#
# Cache-aside like the Yahoo data: a fresh copy for 12h, and a stale copy for
# 14 days that is served when data.gov.il is down. With neither, the
# IsraeliFundsUnavailableError becomes a 503 + Retry-After (see main.py).

import asyncio
import logging

from fastapi import APIRouter, Depends
from pydantic import ValidationError
from redis.asyncio import Redis

from src.dependencies import get_redis_client
from src.infrastructure.israeli_funds_adapter import (
    FundCategory,
    IsraeliFundsSnapshot,
    IsraeliFundsUnavailableError,
    israeli_funds_client,
)
from src.infrastructure.redis_cache import (
    IL_FUNDS_STALE_TTL,
    IL_FUNDS_TTL,
    cache_get,
    cache_set,
    get_il_funds_cache_key,
    get_il_funds_stale_cache_key,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/funds", tags=["funds"])

# One refresh per category at a time: concurrent cache misses wait for it and
# then read the cache, instead of each calling data.gov.il.
_refresh_locks: dict[str, asyncio.Lock] = {}


def _parse(cached: str | None) -> IsraeliFundsSnapshot | None:
    if cached is None:
        return None
    try:
        return IsraeliFundsSnapshot.model_validate_json(cached)
    except ValidationError:
        return None


async def get_funds_cached(category: FundCategory, redis: Redis) -> IsraeliFundsSnapshot:
    fresh = _parse(await cache_get(redis, get_il_funds_cache_key(category)))
    if fresh is not None:
        return fresh

    lock = _refresh_locks.setdefault(category, asyncio.Lock())
    async with lock:
        fresh = _parse(await cache_get(redis, get_il_funds_cache_key(category)))
        if fresh is not None:
            return fresh
        try:
            snapshot = await israeli_funds_client.fetch_category(category)
        except IsraeliFundsUnavailableError as exc:
            stale = _parse(await cache_get(redis, get_il_funds_stale_cache_key(category)))
            if stale is not None:
                logger.warning("Serving stale %s funds: %s", category, exc)
                return stale
            raise
        payload = snapshot.model_dump_json()
        await cache_set(redis, get_il_funds_cache_key(category), payload, ttl=IL_FUNDS_TTL)
        await cache_set(
            redis, get_il_funds_stale_cache_key(category), payload, ttl=IL_FUNDS_STALE_TTL
        )
        return snapshot


@router.get("/{category}")
async def get_funds(
    category: FundCategory,
    redis: Redis = Depends(get_redis_client),
) -> IsraeliFundsSnapshot:
    return await get_funds_cached(category, redis)
