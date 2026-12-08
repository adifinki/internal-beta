# Israeli long-term savings funds from the Ministry of Finance (Capital Market
# Authority) open data on data.gov.il:
#   - Gemel-Net:  provident funds, incl. Kupat Gemel LeHashkaa and Keren Hishtalmut
#   - Pensia-Net: pension funds
# Each is a monthly report per fund track: fees, returns, assets and exposures
# (stocks, abroad, foreign currency). Free, no key, updated daily as funds
# report; a month's figures appear about 4-6 weeks after it ends.
#
# The CKAN datastore API is used with filters, so one category is one small
# request (a few hundred rows) instead of the 27 MB full CSV. Calls are
# serialised per process and failures raise IsraeliFundsUnavailableError, which
# the app turns into 503 + Retry-After like a Yahoo throttle.

import asyncio
import json
import logging
from typing import Any, Literal, cast

import httpx
from pydantic import BaseModel

logger = logging.getLogger(__name__)

DATASTORE_URL = "https://data.gov.il/api/3/action/datastore_search"
TIMEOUT = 20.0  # seconds; a filtered query answers in well under a second
RETRY_AFTER = 300  # seconds to tell callers when data.gov.il is down
MAX_ROWS = 5000  # a category has ~250-600 tracks over two months

FundCategory = Literal["pension", "kupat_gemel_lehashkaa", "keren_hishtalmut"]

# "2024 to today" resources; older years live in other, frozen resources.
GEMEL_NET_RESOURCE = "a30dcbea-a1d2-482c-ae29-8f781f5025fb"
PENSIA_NET_RESOURCE = "6d47d6b5-cb08-488b-b333-f1e717b1e1bd"

# Which resource and FUND_CLASSIFICATION values make up each category.
CATEGORY_SOURCES: dict[FundCategory, tuple[str, list[str]]] = {
    # New comprehensive pension funds and general (supplementary) funds.
    "pension": (PENSIA_NET_RESOURCE, ["קרנות חדשות", "קרנות כלליות"]),
    "kupat_gemel_lehashkaa": (GEMEL_NET_RESOURCE, ["קופת גמל להשקעה"]),
    "keren_hishtalmut": (GEMEL_NET_RESOURCE, ["קרנות השתלמות"]),
}

SOURCE_NAMES = {
    GEMEL_NET_RESOURCE: "Gemel-Net (Ministry of Finance, data.gov.il)",
    PENSIA_NET_RESOURCE: "Pensia-Net (Ministry of Finance, data.gov.il)",
}


class IsraeliFundsUnavailableError(Exception):
    """data.gov.il did not answer usefully (network, 5xx, 429, bad payload)."""

    def __init__(self, message: str, retry_after: int = RETRY_AFTER) -> None:
        super().__init__(message)
        self.retry_after = retry_after


class IsraeliFund(BaseModel):
    """One fund track's latest monthly report. Percent fields are in percent
    (0.62 means 0.62%), exposures are a share of the track's assets."""

    fund_id: int
    name: str
    category: FundCategory
    classification: str
    company: str
    specialization: str | None
    sub_specialization: str | None
    report_period: str  # "YYYY-MM"
    total_assets_ils_m: float | None  # NIS millions
    management_fee_pct: float | None  # annual, on the accumulated balance
    deposit_fee_pct: float | None  # on each deposit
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
    report_period: str  # newest period in the snapshot
    funds: list[IsraeliFund]


def _num(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if out == out else None  # drop NaN


def _share_of_assets(exposure_ils_m: Any, total_ils_m: float | None) -> float | None:
    """Exposures are reported in NIS millions; turn one into % of assets."""
    exposure = _num(exposure_ils_m)
    if exposure is None or total_ils_m is None or total_ils_m <= 0:
        return None
    return round(exposure / total_ils_m * 100, 2)


def _period(raw: Any) -> str:
    text = str(int(cast(float, raw)))
    return f"{text[:4]}-{text[4:6]}"


def parse_fund(record: dict[str, Any], category: FundCategory) -> IsraeliFund:
    name = str(record.get("FUND_NAME") or "").strip()
    if not name:
        raise ValueError("fund has no name")
    total = _num(record.get("TOTAL_ASSETS"))
    return IsraeliFund(
        fund_id=int(record["FUND_ID"]),
        name=name,
        category=category,
        classification=str(record.get("FUND_CLASSIFICATION") or "").strip(),
        company=str(record.get("MANAGING_CORPORATION") or "").strip(),
        specialization=record.get("SPECIALIZATION") or None,
        sub_specialization=record.get("SUB_SPECIALIZATION") or None,
        report_period=_period(record["REPORT_PERIOD"]),
        total_assets_ils_m=total,
        management_fee_pct=_num(record.get("AVG_ANNUAL_MANAGEMENT_FEE")),
        deposit_fee_pct=_num(record.get("AVG_DEPOSIT_FEE")),
        ytd_return_pct=_num(record.get("YEAR_TO_DATE_YIELD")),
        return_3y_annual_pct=_num(record.get("AVG_ANNUAL_YIELD_TRAILING_3YRS")),
        return_5y_annual_pct=_num(record.get("AVG_ANNUAL_YIELD_TRAILING_5YRS")),
        std_dev_pct=_num(record.get("STANDARD_DEVIATION")),
        sharpe=_num(record.get("SHARPE_RATIO")),
        stock_exposure_pct=_share_of_assets(record.get("STOCK_MARKET_EXPOSURE"), total),
        foreign_exposure_pct=_share_of_assets(record.get("FOREIGN_EXPOSURE"), total),
        fx_exposure_pct=_share_of_assets(record.get("FOREIGN_CURRENCY_EXPOSURE"), total),
        liquid_assets_pct=_num(record.get("LIQUID_ASSETS_PERCENT")),
    )


def latest_per_fund(
    records: list[dict[str, Any]], category: FundCategory
) -> list[IsraeliFund]:
    """Keep each fund's newest report, skipping closed or empty tracks."""
    newest: dict[int, dict[str, Any]] = {}
    for record in records:
        try:
            fund_id = int(record["FUND_ID"])
            period = int(record["REPORT_PERIOD"])
        except (KeyError, TypeError, ValueError):
            continue
        current = newest.get(fund_id)
        if current is None or period > int(current["REPORT_PERIOD"]):
            newest[fund_id] = record

    funds: list[IsraeliFund] = []
    for record in newest.values():
        total = _num(record.get("TOTAL_ASSETS"))
        if total is None or total <= 0:
            continue  # a track with no money in it is closed or not launched
        try:
            funds.append(parse_fund(record, category))
        except (KeyError, TypeError, ValueError) as exc:
            logger.warning("Skipping malformed fund record %s: %s", record.get("FUND_ID"), exc)
    funds.sort(key=lambda f: (f.company, f.name))
    return funds


def _previous_period(period: int) -> int:
    year, month = divmod(period, 100)
    return period - 1 if month > 1 else (year - 1) * 100 + 12


class IsraeliFundsClient:
    def __init__(self, http: httpx.AsyncClient | None = None) -> None:
        self._http = http
        self._lock = asyncio.Lock()  # one data.gov.il call at a time

    async def _get(self, params: dict[str, str]) -> dict[str, Any]:
        client = self._http or httpx.AsyncClient(timeout=TIMEOUT)
        try:
            async with self._lock:
                res = await client.get(DATASTORE_URL, params=params, timeout=TIMEOUT)
        except httpx.HTTPError as exc:
            raise IsraeliFundsUnavailableError(f"data.gov.il unreachable: {exc!r}") from exc
        finally:
            if self._http is None:
                await client.aclose()

        if res.status_code != 200:
            raise IsraeliFundsUnavailableError(f"data.gov.il answered {res.status_code}")
        try:
            body: Any = res.json()
        except json.JSONDecodeError as exc:
            # The site sometimes answers a bot check page instead of JSON.
            raise IsraeliFundsUnavailableError("data.gov.il answered non-JSON") from exc
        if not isinstance(body, dict):
            raise IsraeliFundsUnavailableError("data.gov.il answered no object")
        payload = cast(dict[str, Any], body)
        if not payload.get("success"):
            raise IsraeliFundsUnavailableError("data.gov.il query failed")
        result = payload.get("result")
        if not isinstance(result, dict):
            raise IsraeliFundsUnavailableError("data.gov.il answered no result")
        return cast(dict[str, Any], result)

    async def fetch_category(self, category: FundCategory) -> IsraeliFundsSnapshot:
        resource, classifications = CATEGORY_SOURCES[category]

        head = await self._get(
            {
                "resource_id": resource,
                "limit": "1",
                "sort": "REPORT_PERIOD desc",
                "fields": "REPORT_PERIOD",
            }
        )
        head_records = cast(list[dict[str, Any]], head.get("records") or [])
        if not head_records:
            raise IsraeliFundsUnavailableError("data.gov.il answered no periods")
        latest = int(head_records[0]["REPORT_PERIOD"])

        # The newest month fills in over a few weeks as funds report, so read
        # two months and keep each fund's newest row.
        periods = [latest, _previous_period(latest)]
        body = await self._get(
            {
                "resource_id": resource,
                "limit": str(MAX_ROWS),
                "filters": json.dumps(
                    {"REPORT_PERIOD": periods, "FUND_CLASSIFICATION": classifications},
                    ensure_ascii=False,
                ),
            }
        )
        records = cast(list[dict[str, Any]], body.get("records") or [])
        funds = latest_per_fund(records, category)
        if not funds:
            raise IsraeliFundsUnavailableError(f"data.gov.il answered no {category} funds")
        return IsraeliFundsSnapshot(
            category=category,
            source=SOURCE_NAMES[resource],
            report_period=_period(latest),
            funds=funds,
        )


israeli_funds_client = IsraeliFundsClient()
