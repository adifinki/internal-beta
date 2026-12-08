"""Israeli savings funds from Gemel-Net / Pensia-Net (data.gov.il).

Parsing: exposures in NIS millions become % of assets, each fund keeps its
newest month, closed tracks are dropped. Route: cached, single source call,
stale copy when data.gov.il is down, 503 when there is nothing to serve.
"""

import json
from typing import Any
from unittest.mock import AsyncMock, patch

import httpx
import pytest
from fastapi.testclient import TestClient

from src.infrastructure.israeli_funds_adapter import (
    GEMEL_NET_RESOURCE,
    IsraeliFundsClient,
    IsraeliFundsSnapshot,
    IsraeliFundsUnavailableError,
    latest_per_fund,
    parse_fund,
)
from src.infrastructure.redis_cache import (
    IL_FUNDS_STALE_TTL,
    IL_FUNDS_TTL,
    get_il_funds_cache_key,
    get_il_funds_stale_cache_key,
)
from src.main import app


def record(**overrides: Any) -> dict[str, Any]:
    # Shape and values of a real Gemel-Net row (Analyst general track, 2026-10).
    base: dict[str, Any] = {
        "FUND_ID": 7834,
        "FUND_NAME": "אנליסט מסלולית - קופת גמל להשקעה כללי",
        "FUND_CLASSIFICATION": "קופת גמל להשקעה",
        "MANAGING_CORPORATION": 'אנליסט קופות גמל בע"מ',
        "REPORT_PERIOD": 202610,
        "SPECIALIZATION": "כללי",
        "SUB_SPECIALIZATION": "כללי",
        "TOTAL_ASSETS": 2000.0,
        "AVG_ANNUAL_MANAGEMENT_FEE": 0.62,
        "AVG_DEPOSIT_FEE": 0.0,
        "YEAR_TO_DATE_YIELD": 6.05,
        "AVG_ANNUAL_YIELD_TRAILING_3YRS": 9.1,
        "AVG_ANNUAL_YIELD_TRAILING_5YRS": 7.5,
        "STANDARD_DEVIATION": 2.1,
        "SHARPE_RATIO": 1.3,
        "LIQUID_ASSETS_PERCENT": 91.4,
        "STOCK_MARKET_EXPOSURE": 1032.0,
        "FOREIGN_EXPOSURE": 726.0,
        "FOREIGN_CURRENCY_EXPOSURE": 404.0,
    }
    base.update(overrides)
    return base


class TestParseFund:
    def test_exposures_become_percent_of_assets(self) -> None:
        fund = parse_fund(record(), "kupat_gemel_lehashkaa")
        assert fund.stock_exposure_pct == pytest.approx(51.6)
        assert fund.foreign_exposure_pct == pytest.approx(36.3)
        assert fund.fx_exposure_pct == pytest.approx(20.2)

    def test_fees_and_returns_are_kept_in_percent(self) -> None:
        fund = parse_fund(record(), "kupat_gemel_lehashkaa")
        assert fund.management_fee_pct == 0.62
        assert fund.deposit_fee_pct == 0.0
        assert fund.ytd_return_pct == 6.05
        assert fund.return_5y_annual_pct == 7.5
        assert fund.report_period == "2026-10"
        assert fund.specialization == "כללי"

    def test_missing_figures_are_none_not_zero(self) -> None:
        fund = parse_fund(
            record(
                STOCK_MARKET_EXPOSURE=None,
                AVG_ANNUAL_YIELD_TRAILING_5YRS=None,
                AVG_ANNUAL_MANAGEMENT_FEE=None,
            ),
            "keren_hishtalmut",
        )
        assert fund.stock_exposure_pct is None
        assert fund.return_5y_annual_pct is None
        assert fund.management_fee_pct is None

    def test_exposure_above_assets_is_kept(self) -> None:
        # S&P 500 trackers report foreign exposure above 100% (currency hedges).
        fund = parse_fund(record(FOREIGN_EXPOSURE=2278.0), "kupat_gemel_lehashkaa")
        assert fund.foreign_exposure_pct == pytest.approx(113.9)


class TestLatestPerFund:
    def test_keeps_newest_month_per_fund(self) -> None:
        funds = latest_per_fund(
            [
                record(REPORT_PERIOD=202609, YEAR_TO_DATE_YIELD=5.0),
                record(REPORT_PERIOD=202610, YEAR_TO_DATE_YIELD=6.05),
                record(FUND_ID=99, REPORT_PERIOD=202609),  # not reported yet for Oct
            ],
            "kupat_gemel_lehashkaa",
        )
        by_id = {f.fund_id: f for f in funds}
        assert by_id[7834].ytd_return_pct == 6.05
        assert by_id[99].report_period == "2026-09"

    def test_drops_tracks_with_no_assets(self) -> None:
        funds = latest_per_fund(
            [record(TOTAL_ASSETS=0), record(FUND_ID=2, TOTAL_ASSETS=None)],
            "pension",
        )
        assert funds == []

    def test_skips_malformed_rows(self) -> None:
        funds = latest_per_fund(
            [record(), {"FUND_ID": "x"}, record(FUND_ID=5, FUND_NAME=None)],
            "pension",
        )
        assert [f.fund_id for f in funds] == [7834]


def _datastore(records: list[dict[str, Any]]) -> dict[str, Any]:
    return {"success": True, "result": {"records": records}}


class TestClientFetch:
    async def test_reads_latest_two_months_of_the_category(self) -> None:
        calls: list[dict[str, str]] = []

        def handler(request: httpx.Request) -> httpx.Response:
            params = dict(request.url.params)
            calls.append(params)
            if params.get("limit") == "1":
                return httpx.Response(200, json=_datastore([{"REPORT_PERIOD": 202601}]))
            return httpx.Response(200, json=_datastore([record(REPORT_PERIOD=202601)]))

        http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        snapshot = await IsraeliFundsClient(http).fetch_category("keren_hishtalmut")

        assert snapshot.report_period == "2026-01"
        assert snapshot.funds[0].category == "keren_hishtalmut"
        assert calls[1]["resource_id"] == GEMEL_NET_RESOURCE
        filters = json.loads(calls[1]["filters"])
        assert filters["REPORT_PERIOD"] == [202601, 202512]  # wraps the year
        assert filters["FUND_CLASSIFICATION"] == ["קרנות השתלמות"]

    @pytest.mark.parametrize(
        "response",
        [
            httpx.Response(503, text="busy"),
            httpx.Response(429, text="slow down"),
            httpx.Response(200, text="<html>bot check</html>"),
            httpx.Response(200, json={"success": False, "error": {}}),
            httpx.Response(200, json=_datastore([])),
        ],
    )
    async def test_bad_answers_raise_unavailable(self, response: httpx.Response) -> None:
        http = httpx.AsyncClient(transport=httpx.MockTransport(lambda _: response))
        with pytest.raises(IsraeliFundsUnavailableError):
            await IsraeliFundsClient(http).fetch_category("pension")

    async def test_network_error_raises_unavailable(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectTimeout("timed out", request=request)

        http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        with pytest.raises(IsraeliFundsUnavailableError):
            await IsraeliFundsClient(http).fetch_category("pension")


class FakeRedis:
    def __init__(self) -> None:
        self.store: dict[str, str] = {}
        self.ttls: dict[str, int | None] = {}

    async def get(self, key: str) -> str | None:
        return self.store.get(key)

    async def set(self, key: str, value: str, ex: int | None = None) -> None:
        self.store[key] = value
        self.ttls[key] = ex


@pytest.fixture
def redis() -> FakeRedis:
    fake = FakeRedis()
    app.state.redis = fake
    return fake


@pytest.fixture
def client(redis: FakeRedis) -> TestClient:
    return TestClient(app)


def _snapshot(ytd: float = 6.05) -> IsraeliFundsSnapshot:
    return IsraeliFundsSnapshot(
        category="kupat_gemel_lehashkaa",
        source="Gemel-Net",
        report_period="2026-10",
        funds=[parse_fund(record(YEAR_TO_DATE_YIELD=ytd), "kupat_gemel_lehashkaa")],
    )


FETCH = "src.routes.funds.israeli_funds_client.fetch_category"


class TestFundsRoute:
    @patch(FETCH)
    def test_second_request_is_served_from_cache(
        self, fetch: AsyncMock, client: TestClient, redis: FakeRedis
    ) -> None:
        fetch.return_value = _snapshot()
        first = client.get("/funds/kupat_gemel_lehashkaa")
        second = client.get("/funds/kupat_gemel_lehashkaa")

        assert first.status_code == second.status_code == 200
        assert first.json() == second.json()
        assert first.json()["funds"][0]["management_fee_pct"] == 0.62
        fetch.assert_awaited_once()
        key = get_il_funds_cache_key("kupat_gemel_lehashkaa")
        assert redis.ttls[key] == IL_FUNDS_TTL
        assert redis.ttls[get_il_funds_stale_cache_key("kupat_gemel_lehashkaa")] == (
            IL_FUNDS_STALE_TTL
        )

    @patch(FETCH)
    def test_source_down_serves_stale_copy(
        self, fetch: AsyncMock, client: TestClient, redis: FakeRedis
    ) -> None:
        redis.store[get_il_funds_stale_cache_key("kupat_gemel_lehashkaa")] = (
            _snapshot(ytd=4.2).model_dump_json()
        )
        fetch.side_effect = IsraeliFundsUnavailableError("down")

        res = client.get("/funds/kupat_gemel_lehashkaa")

        assert res.status_code == 200
        assert res.json()["funds"][0]["ytd_return_pct"] == 4.2

    @patch(FETCH)
    def test_source_down_and_nothing_cached_is_503(
        self, fetch: AsyncMock, client: TestClient
    ) -> None:
        fetch.side_effect = IsraeliFundsUnavailableError("down", retry_after=300)

        res = client.get("/funds/pension")

        assert res.status_code == 503
        assert res.headers["Retry-After"] == "300"
        assert res.json()["code"] == "data_provider_busy"

    def test_unknown_category_is_422(self, client: TestClient) -> None:
        assert client.get("/funds/crypto").status_code == 422
