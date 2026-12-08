"""Turn an Israeli savings-fund balance into ETF holdings.

Gemel-Net and Pensia-Net report, per fund track and month, how much of the
track is exposed to stocks and how much is exposed abroad (both as a share of
assets). They do not split the stocks by country, so the split is estimated
by taking the stocks to be as foreign as the track as a whole:

    stocks abroad    = stock exposure * min(foreign exposure, 100%)
    stocks in Israel = stock exposure - stocks abroad
    everything else  = 1 - stock exposure (bonds, cash, loans, real estate...)

This is exact for stock-only and index tracks (there the foreign exposure is
the stocks' own). For mixed (general) tracks it leans towards Israel, since
their foreign money is mostly stocks; the other simple rule, min(stocks,
foreign), put every stock of a general track abroad on real data. Stocks abroad are proxied by ACWI (MSCI All Country World), or SPY
/ QQQ for tracks that follow the S&P 500 / Nasdaq 100; stocks in Israel by EIS
(iShares MSCI Israel). Bonds, cash and other assets have no honest ETF stand-in
here and are reported, never turned into shares.

Exposures can pass 100% (futures in index tracks), and are kept as they are:
the risk the money carries is the exposure, not the cash.
"""

import re

from src.schemas.funds_schemas import (
    AllocationSlice,
    DerivedHolding,
    DerivedHoldingSource,
    FundCategoryCatalog,
    FundCompany,
    FundSelection,
    FundWithAllocation,
    IsraeliFund,
    IsraeliFundsSnapshot,
    SelectionBreakdown,
    SliceBreakdown,
)

ISRAEL_STOCKS_PROXY = "EIS"
WORLD_STOCKS_PROXY = "ACWI"
SP500_PROXY = "SPY"
NASDAQ_PROXY = "QQQ"

LABEL_ABROAD = "Stocks abroad"
LABEL_ISRAEL = "Stocks in Israel"
LABEL_OTHER = "Bonds, cash and other assets"
LABEL_UNKNOWN = "Allocation not reported"

# Below half a percent a slice is reporting noise (a 99.99% stock track's
# 0.01% "bonds"), not an allocation; it is left out.
MIN_SLICE = 0.005

_SP500 = re.compile(r"s\s*&\s*p", re.IGNORECASE)
_NASDAQ = re.compile(r"nasdaq|נאסד", re.IGNORECASE)


def foreign_stocks_proxy(fund: IsraeliFund) -> str:
    text = " ".join(filter(None, [fund.name, fund.sub_specialization]))
    if _SP500.search(text):
        return SP500_PROXY
    if _NASDAQ.search(text):
        return NASDAQ_PROXY
    return WORLD_STOCKS_PROXY


def fund_allocation(fund: IsraeliFund) -> list[AllocationSlice]:
    if fund.stock_exposure_pct is None:
        return [AllocationSlice(label=LABEL_UNKNOWN, fraction=1.0, proxy_ticker=None)]

    stocks = max(fund.stock_exposure_pct, 0.0) / 100
    foreign = max(fund.foreign_exposure_pct or 0.0, 0.0) / 100
    abroad = stocks * min(foreign, 1.0)
    israel = stocks - abroad
    other = max(0.0, 1.0 - stocks)

    slices: list[AllocationSlice] = []
    if abroad >= MIN_SLICE:
        slices.append(
            AllocationSlice(
                label=LABEL_ABROAD, fraction=abroad, proxy_ticker=foreign_stocks_proxy(fund)
            )
        )
    if israel >= MIN_SLICE:
        slices.append(
            AllocationSlice(label=LABEL_ISRAEL, fraction=israel, proxy_ticker=ISRAEL_STOCKS_PROXY)
        )
    if other >= MIN_SLICE:
        slices.append(AllocationSlice(label=LABEL_OTHER, fraction=other, proxy_ticker=None))
    return slices


def build_category_catalog(snapshot: IsraeliFundsSnapshot) -> FundCategoryCatalog:
    """Group a category's funds by managing company, biggest first."""
    by_company: dict[str, list[FundWithAllocation]] = {}
    for fund in snapshot.funds:
        by_company.setdefault(fund.company, []).append(
            FundWithAllocation(**fund.model_dump(), allocation=fund_allocation(fund))
        )

    def assets(funds: list[FundWithAllocation]) -> float:
        return sum(f.total_assets_ils_m or 0.0 for f in funds)

    companies = [
        FundCompany(
            company=company,
            funds=sorted(funds, key=lambda f: -(f.total_assets_ils_m or 0.0)),
        )
        for company, funds in sorted(by_company.items(), key=lambda kv: -assets(kv[1]))
    ]
    return FundCategoryCatalog(
        category=snapshot.category,
        source=snapshot.source,
        report_period=snapshot.report_period,
        companies=companies,
    )


def amount_in_usd(selection: FundSelection, usd_ils_rate: float | None) -> float | None:
    """The balance in dollars; None when it is in NIS and no rate is known."""
    if selection.currency == "USD":
        return selection.amount
    if usd_ils_rate is None or usd_ils_rate <= 0:
        return None
    return selection.amount / usd_ils_rate


def derive_selection(
    selection: FundSelection,
    fund: IsraeliFund,
    prices: dict[str, float],
    usd_ils_rate: float | None,
) -> tuple[SelectionBreakdown, list[DerivedHolding]]:
    amount_usd = amount_in_usd(selection, usd_ils_rate)
    if amount_usd is None:
        raise ValueError("NIS amount without a USD/ILS rate")

    source = DerivedHoldingSource(
        category=fund.category, fund_id=fund.fund_id, fund_name=fund.name, company=fund.company
    )
    slices: list[SliceBreakdown] = []
    holdings: list[DerivedHolding] = []
    counted = 0.0
    for part in fund_allocation(fund):
        slice_usd = amount_usd * part.fraction
        price = prices.get(part.proxy_ticker) if part.proxy_ticker else None
        shares = slice_usd / price if price is not None and price > 0 else None
        if shares is not None and part.proxy_ticker is not None:
            holdings.append(DerivedHolding(ticker=part.proxy_ticker, shares=shares, source=source))
            counted += slice_usd
        slices.append(SliceBreakdown(**part.model_dump(), amount_usd=slice_usd, shares=shares))

    breakdown = SelectionBreakdown(
        category=fund.category,
        fund_id=fund.fund_id,
        fund_name=fund.name,
        company=fund.company,
        report_period=fund.report_period,
        amount=selection.amount,
        currency=selection.currency,
        usd_ils_rate=usd_ils_rate if selection.currency == "ILS" else None,
        amount_usd=amount_usd,
        slices=slices,
        counted_usd=counted,
    )
    return breakdown, holdings


def proxy_tickers(funds: list[IsraeliFund]) -> list[str]:
    return sorted(
        {
            part.proxy_ticker
            for fund in funds
            for part in fund_allocation(fund)
            if part.proxy_ticker is not None
        }
    )
