"""Routes: GET /portfolio/funds/{category} and POST /portfolio/funds/derive-holdings.

market-data calls are patched; a 503 from it must come back as 503 +
Retry-After, never as a 200 with the fund silently missing.
"""

from typing import Any
from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient

from src.infrastructure.market_data_client import MarketDataBusyError
from src.main import app
from src.schemas.funds_schemas import IsraeliFundsSnapshot
from tests.test_funds_domain import fund


@pytest.fixture
def client() -> TestClient:
    app.state.redis = AsyncMock()
    app.state.market_data_client = AsyncMock()
    return TestClient(app)


def snapshot(category: str = "kupat_gemel_lehashkaa", **overrides: Any) -> IsraeliFundsSnapshot:
    return IsraeliFundsSnapshot(
        category=category,  # pyright: ignore[reportArgumentType]
        source="Gemel-Net",
        report_period="2026-10",
        funds=[fund(category=category, **overrides)],
    )


INFO = {
    "ACWI": {"regularMarketPrice": 121.0},
    "EIS": {"regularMarketPrice": 110.0},
    "ILS=X": {"regularMarketPrice": 3.3},
}


def body(**overrides: Any) -> dict[str, Any]:
    selection: dict[str, Any] = {
        "category": "kupat_gemel_lehashkaa",
        "fund_id": 7834,
        "amount": 330_000,
        "currency": "ILS",
    }
    selection.update(overrides)
    return {"selections": [selection]}


class TestGetCategory:
    @patch("src.routes.funds.fetch_funds")
    def test_lists_funds_with_fees_returns_and_split(
        self, fetch_funds: AsyncMock, client: TestClient
    ) -> None:
        fetch_funds.return_value = snapshot()
        res = client.get("/portfolio/funds/kupat_gemel_lehashkaa")

        assert res.status_code == 200
        f = res.json()["companies"][0]["funds"][0]
        assert f["management_fee_pct"] == 0.62
        assert f["return_5y_annual_pct"] == 7.5
        assert [s["proxy_ticker"] for s in f["allocation"]] == ["ACWI", "EIS", None]

    @patch("src.routes.funds.fetch_funds")
    def test_busy_source_is_503(self, fetch_funds: AsyncMock, client: TestClient) -> None:
        fetch_funds.side_effect = MarketDataBusyError(300)
        res = client.get("/portfolio/funds/pension")
        assert res.status_code == 503
        assert res.headers["Retry-After"] == "300"
        assert res.json()["code"] == "data_provider_busy"

    def test_unknown_category_is_422(self, client: TestClient) -> None:
        assert client.get("/portfolio/funds/crypto").status_code == 422


class TestDeriveHoldings:
    @patch("src.routes.funds.fetch_info_batch")
    @patch("src.routes.funds.fetch_funds")
    def test_nis_balance_to_holdings(
        self, fetch_funds: AsyncMock, fetch_info: AsyncMock, client: TestClient
    ) -> None:
        fetch_funds.return_value = snapshot()
        fetch_info.return_value = INFO

        res = client.post("/portfolio/funds/derive-holdings", json=body())

        assert res.status_code == 200
        data = res.json()
        shares = {h["ticker"]: h["shares"] for h in data["holdings"]}
        assert shares["ACWI"] == pytest.approx(100_000 * 0.516 * 0.363 / 121.0)
        assert shares["EIS"] == pytest.approx(100_000 * 0.516 * 0.637 / 110.0)
        sel = data["selections"][0]
        assert sel["amount_usd"] == pytest.approx(100_000)
        assert sel["counted_usd"] == pytest.approx(51_600)
        assert data["missing"] == []
        # Only the proxies of the chosen fund, plus the rate.
        assert sorted(fetch_info.call_args.args[1]) == ["ACWI", "EIS", "ILS=X"]

    @patch("src.routes.funds.fetch_info_batch")
    @patch("src.routes.funds.fetch_funds")
    def test_usd_balance_needs_no_rate(
        self, fetch_funds: AsyncMock, fetch_info: AsyncMock, client: TestClient
    ) -> None:
        fetch_funds.return_value = snapshot()
        fetch_info.return_value = INFO

        res = client.post(
            "/portfolio/funds/derive-holdings", json=body(amount=10_000, currency="USD")
        )

        assert res.status_code == 200
        assert "ILS=X" not in fetch_info.call_args.args[1]
        assert res.json()["selections"][0]["usd_ils_rate"] is None

    @patch("src.routes.funds.fetch_info_batch")
    @patch("src.routes.funds.fetch_funds")
    def test_closed_fund_is_reported_missing(
        self, fetch_funds: AsyncMock, fetch_info: AsyncMock, client: TestClient
    ) -> None:
        fetch_funds.return_value = snapshot()
        fetch_info.return_value = INFO

        res = client.post("/portfolio/funds/derive-holdings", json=body(fund_id=1))

        assert res.status_code == 200
        assert res.json()["missing"] == [
            {"category": "kupat_gemel_lehashkaa", "fund_id": 1}
        ]
        assert res.json()["holdings"] == []

    @patch("src.routes.funds.fetch_info_batch")
    @patch("src.routes.funds.fetch_funds")
    def test_price_throttle_is_503_not_empty_holdings(
        self, fetch_funds: AsyncMock, fetch_info: AsyncMock, client: TestClient
    ) -> None:
        fetch_funds.return_value = snapshot()
        fetch_info.side_effect = MarketDataBusyError(60)

        res = client.post("/portfolio/funds/derive-holdings", json=body())

        assert res.status_code == 503
        assert res.headers["Retry-After"] == "60"

    @patch("src.routes.funds.fetch_info_batch")
    @patch("src.routes.funds.fetch_funds")
    def test_missing_rate_is_503(
        self, fetch_funds: AsyncMock, fetch_info: AsyncMock, client: TestClient
    ) -> None:
        fetch_funds.return_value = snapshot()
        fetch_info.return_value = {k: v for k, v in INFO.items() if k != "ILS=X"}

        res = client.post("/portfolio/funds/derive-holdings", json=body())

        assert res.status_code == 503

    def test_empty_selections(self, client: TestClient) -> None:
        res = client.post("/portfolio/funds/derive-holdings", json={"selections": []})
        assert res.status_code == 200
        assert res.json() == {"holdings": [], "selections": [], "missing": []}

    @pytest.mark.parametrize("amount", [0, -5, 1e13])
    def test_bad_amount_is_422(self, amount: float, client: TestClient) -> None:
        res = client.post("/portfolio/funds/derive-holdings", json=body(amount=amount))
        assert res.status_code == 422

    def test_infinite_amount_is_422_not_500(self, client: TestClient) -> None:
        res = client.post(
            "/portfolio/funds/derive-holdings",
            content='{"selections":[{"category":"pension","fund_id":1,"amount":Infinity}]}',
            headers={"Content-Type": "application/json"},
        )
        assert res.status_code == 422

    def test_bad_currency_is_422(self, client: TestClient) -> None:
        res = client.post("/portfolio/funds/derive-holdings", json=body(currency="EUR"))
        assert res.status_code == 422

    def test_too_many_selections_is_422(self, client: TestClient) -> None:
        sel = body()["selections"][0]
        res = client.post("/portfolio/funds/derive-holdings", json={"selections": [sel] * 17})
        assert res.status_code == 422
