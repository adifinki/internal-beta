from typing import Literal

from pydantic import BaseModel, Field

FundCategory = Literal["pension", "kupat_gemel_lehashkaa", "keren_hishtalmut"]
Currency = Literal["ILS", "USD"]


class IsraeliFund(BaseModel):
    """One fund track's latest monthly report, as market-data serves it from
    Gemel-Net / Pensia-Net. Percent fields are in percent (0.62 = 0.62%)."""

    fund_id: int
    name: str
    category: FundCategory
    classification: str
    company: str
    specialization: str | None
    sub_specialization: str | None
    report_period: str
    total_assets_ils_m: float | None
    management_fee_pct: float | None
    deposit_fee_pct: float | None
    ytd_return_pct: float | None
    return_3y_annual_pct: float | None
    return_5y_annual_pct: float | None
    std_dev_pct: float | None
    sharpe: float | None
    stock_exposure_pct: float | None
    foreign_exposure_pct: float | None
    fx_exposure_pct: float | None
    liquid_assets_pct: float | None


class IsraeliFundsSnapshot(BaseModel):
    category: FundCategory
    source: str
    report_period: str
    funds: list[IsraeliFund]


class AllocationSlice(BaseModel):
    """A share of a fund's balance and the ETF that stands in for it."""

    label: str
    fraction: float  # of the fund's balance, 0.25 = 25%
    proxy_ticker: str | None  # None: not stocks, so not turned into shares


class FundWithAllocation(IsraeliFund):
    allocation: list[AllocationSlice]


class FundCompany(BaseModel):
    company: str
    funds: list[FundWithAllocation]


class FundCategoryCatalog(BaseModel):
    category: FundCategory
    source: str
    report_period: str
    companies: list[FundCompany]


class FundSelection(BaseModel):
    category: FundCategory
    fund_id: int
    # gt=0 rejects zero/negative amounts; le=1e12 is a generous sanity ceiling;
    # allow_inf_nan=False rejects NaN/Infinity, which Pydantic otherwise accepts
    # for floats but which would break the frontend's JSON.parse.
    amount: float = Field(gt=0, le=1e12, allow_inf_nan=False)
    currency: Currency = "ILS"


class DeriveHoldingsRequest(BaseModel):
    # The UI has 3 fixed category slots; 16 leaves room without inviting abuse.
    selections: list[FundSelection] = Field(max_length=16)


class DerivedHoldingSource(BaseModel):
    category: FundCategory
    fund_id: int
    fund_name: str
    company: str


class DerivedHolding(BaseModel):
    ticker: str
    shares: float
    source: DerivedHoldingSource


class SliceBreakdown(AllocationSlice):
    amount_usd: float
    shares: float | None  # None: no proxy, or the proxy has no price now


class SelectionBreakdown(BaseModel):
    category: FundCategory
    fund_id: int
    fund_name: str
    company: str
    report_period: str
    amount: float
    currency: Currency
    usd_ils_rate: float | None  # NIS per USD used for the conversion
    amount_usd: float
    slices: list[SliceBreakdown]
    # Dollars that became shares; the rest is bonds, cash and other assets.
    counted_usd: float


class MissingSelection(BaseModel):
    category: FundCategory
    fund_id: int


class DeriveHoldingsResponse(BaseModel):
    holdings: list[DerivedHolding]
    selections: list[SelectionBreakdown]
    # Funds no longer in the latest report (closed or merged tracks).
    missing: list[MissingSelection]
