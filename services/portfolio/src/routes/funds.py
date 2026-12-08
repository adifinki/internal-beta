# GET  /portfolio/funds/{category}       - a category's fund tracks by company,
#                                          with fees, returns and the ETF split
# POST /portfolio/funds/derive-holdings  - fund balances -> ETF holdings
#
# Fund data comes from market-data (/funds, Gemel-Net and Pensia-Net, cached
# there); ETF prices and the USD/ILS rate from market-data's cached ticker
# info, the same prices the Holdings table values positions with. A busy
# provider surfaces as MarketDataBusyError -> 503 + Retry-After (main.py).

import asyncio

import httpx
from fastapi import APIRouter, Body, Depends

from src.dependencies import get_market_data_client
from src.domain.funds import build_category_catalog, derive_selection, proxy_tickers
from src.infrastructure.market_data_client import (
    USD_ILS_TICKER,
    MarketDataBusyError,
    fetch_funds,
    fetch_info_batch,
    prices_from_info,
)
from src.schemas.funds_schemas import (
    DerivedHolding,
    DeriveHoldingsRequest,
    DeriveHoldingsResponse,
    FundCategory,
    FundCategoryCatalog,
    IsraeliFund,
    MissingSelection,
    SelectionBreakdown,
)

router = APIRouter(
    prefix="/portfolio/funds",
    tags=["funds"],
)


@router.get("/{category}")
async def get_fund_category(
    category: FundCategory,
    market_data_client: httpx.AsyncClient = Depends(get_market_data_client),
) -> FundCategoryCatalog:
    snapshot = await fetch_funds(market_data_client, category)
    return build_category_catalog(snapshot)


@router.post("/derive-holdings")
async def post_derive_holdings(
    request: DeriveHoldingsRequest = Body(...),
    market_data_client: httpx.AsyncClient = Depends(get_market_data_client),
) -> DeriveHoldingsResponse:
    if not request.selections:
        return DeriveHoldingsResponse(holdings=[], selections=[], missing=[])

    categories: list[FundCategory] = sorted({s.category for s in request.selections})
    snapshots = await asyncio.gather(*(fetch_funds(market_data_client, c) for c in categories))
    funds_by_key: dict[tuple[str, int], IsraeliFund] = {
        (fund.category, fund.fund_id): fund for snap in snapshots for fund in snap.funds
    }

    chosen = [
        (s, funds_by_key.get((s.category, s.fund_id))) for s in request.selections
    ]
    found = [fund for _, fund in chosen if fund is not None]
    tickers = proxy_tickers(found)
    needs_rate = any(s.currency == "ILS" for s, fund in chosen if fund is not None)
    if needs_rate:
        tickers.append(USD_ILS_TICKER)

    info_by_ticker = await fetch_info_batch(market_data_client, tickers)
    prices = prices_from_info(tickers, info_by_ticker)
    usd_ils_rate = prices.get(USD_ILS_TICKER)
    if needs_rate and usd_ils_rate is None:
        # Without the rate a NIS balance cannot be sized; ask the client to
        # retry rather than answer with the fund silently missing.
        raise MarketDataBusyError()

    holdings: list[DerivedHolding] = []
    breakdowns: list[SelectionBreakdown] = []
    missing: list[MissingSelection] = []
    for selection, fund in chosen:
        if fund is None:
            missing.append(MissingSelection(category=selection.category, fund_id=selection.fund_id))
            continue
        breakdown, fund_holdings = derive_selection(selection, fund, prices, usd_ils_rate)
        breakdowns.append(breakdown)
        holdings.extend(fund_holdings)

    return DeriveHoldingsResponse(holdings=holdings, selections=breakdowns, missing=missing)
