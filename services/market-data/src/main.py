import logging
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

import redis.asyncio as redis
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic_settings import BaseSettings, SettingsConfigDict

from .infrastructure.israeli_funds_adapter import IsraeliFundsUnavailableError
from .infrastructure.provider import FallbackProvider, market_data_provider
from .infrastructure.yfinance_adapter import YahooRateLimitedError
from .routes.funds import router as FundsRouter
from .routes.screener import router as ScreenerRouter
from .routes.tickers import router as TickersRouter


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    redis_url: str = "redis://localhost:6379"


settings = Settings()
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
    app.state.redis = redis.from_url(
        settings.redis_url,
        decode_responses=True,
    )

    yield

    await app.state.redis.aclose()
    if isinstance(market_data_provider, FallbackProvider):
        await market_data_provider.aclose()


app = FastAPI(
    title="Market Data Service",
    version="0.1.0",
    lifespan=lifespan,
)

app.include_router(TickersRouter)
app.include_router(ScreenerRouter)
app.include_router(FundsRouter)


@app.exception_handler(YahooRateLimitedError)
async def yahoo_rate_limited_handler(
    request: Request, exc: YahooRateLimitedError
) -> JSONResponse:
    """Yahoo throttled us: a transient 503 the caller can retry, not a 400."""
    logger.warning("Answering 503 for %s: %s", request.url.path, exc)
    return JSONResponse(
        status_code=503,
        headers={"Retry-After": str(exc.retry_after)},
        content={
            "detail": "Data provider busy (Yahoo Finance rate limit). "
            "Try again in a minute.",
            "code": "data_provider_busy",
            "retry_after": exc.retry_after,
        },
    )


@app.exception_handler(IsraeliFundsUnavailableError)
async def israeli_funds_unavailable_handler(
    request: Request, exc: IsraeliFundsUnavailableError
) -> JSONResponse:
    """data.gov.il is down and nothing is cached: transient, retry later."""
    logger.warning("Answering 503 for %s: %s", request.url.path, exc)
    return JSONResponse(
        status_code=503,
        headers={"Retry-After": str(exc.retry_after)},
        content={
            "detail": "Fund data source (data.gov.il) unavailable. "
            "Try again in a few minutes.",
            "code": "data_provider_busy",
            "retry_after": exc.retry_after,
        },
    )


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}
