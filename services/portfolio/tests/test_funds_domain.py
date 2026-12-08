"""Fund balance -> ETF holdings: the allocation estimate, currency conversion,
share counts and the per-fund breakdown, on figures from real Gemel-Net rows."""

from typing import Any

import pytest

from src.domain.funds import (
    LABEL_ABROAD,
    LABEL_ISRAEL,
    LABEL_OTHER,
    LABEL_UNKNOWN,
    build_category_catalog,
    derive_selection,
    foreign_stocks_proxy,
    fund_allocation,
    proxy_tickers,
)
from src.schemas.funds_schemas import FundSelection, IsraeliFund, IsraeliFundsSnapshot


def fund(**overrides: Any) -> IsraeliFund:
    # Analyst kupat gemel lehashkaa, general track, 2026-10 report.
    base: dict[str, Any] = {
        "fund_id": 7834,
        "name": "אנליסט מסלולית - קופת גמל להשקעה כללי",
        "category": "kupat_gemel_lehashkaa",
        "classification": "קופת גמל להשקעה",
        "company": 'אנליסט קופות גמל בע"מ',
        "specialization": "כללי",
        "sub_specialization": "כללי",
        "report_period": "2026-10",
        "total_assets_ils_m": 2000.0,
        "management_fee_pct": 0.62,
        "deposit_fee_pct": 0.0,
        "ytd_return_pct": 6.05,
        "return_3y_annual_pct": 9.1,
        "return_5y_annual_pct": 7.5,
        "std_dev_pct": 2.1,
        "sharpe": 1.3,
        "stock_exposure_pct": 51.6,
        "foreign_exposure_pct": 36.3,
        "fx_exposure_pct": 20.2,
        "liquid_assets_pct": 91.4,
    }
    base.update(overrides)
    return IsraeliFund(**base)


def by_label(f: IsraeliFund) -> dict[str, tuple[float, str | None]]:
    return {s.label: (s.fraction, s.proxy_ticker) for s in fund_allocation(f)}


class TestFundAllocation:
    def test_general_track_splits_stocks_by_foreign_share(self) -> None:
        # 51.6% stocks in a track that is 36.3% abroad.
        parts = by_label(fund())
        assert parts[LABEL_ABROAD] == (pytest.approx(0.516 * 0.363), "ACWI")
        assert parts[LABEL_ISRAEL] == (pytest.approx(0.516 * 0.637), "EIS")
        assert parts[LABEL_OTHER] == (pytest.approx(0.484), None)
        assert sum(f for f, _ in parts.values()) == pytest.approx(1.0)

    def test_general_track_keeps_israeli_stocks(self) -> None:
        # Meitav hishtalmut general, 2026-10: 48.5% stocks, 55% abroad. The
        # old min(stocks, foreign) rule put all of it abroad.
        parts = by_label(fund(stock_exposure_pct=48.46, foreign_exposure_pct=55.0))
        assert parts[LABEL_ISRAEL][0] == pytest.approx(0.4846 * 0.45)

    def test_stock_track_foreign_share_is_exact(self) -> None:
        # Analyst stocks track: 100.3% stocks, 65.5% abroad.
        parts = by_label(fund(stock_exposure_pct=100.3, foreign_exposure_pct=65.5))
        assert parts[LABEL_ABROAD][0] == pytest.approx(1.003 * 0.655)
        assert parts[LABEL_ISRAEL][0] == pytest.approx(1.003 * 0.345)

    def test_foreign_exposure_above_100_caps_at_all_abroad(self) -> None:
        # Pension index track: 97% stocks, 139% abroad (with currency hedges).
        parts = by_label(fund(stock_exposure_pct=97.0, foreign_exposure_pct=138.8))
        assert parts[LABEL_ABROAD][0] == pytest.approx(0.97)
        assert LABEL_ISRAEL not in parts
        assert parts[LABEL_OTHER][0] == pytest.approx(0.03)

    def test_exposure_above_100_is_kept(self) -> None:
        parts = by_label(fund(stock_exposure_pct=100.6, foreign_exposure_pct=0.0))
        assert parts == {LABEL_ISRAEL: (pytest.approx(1.006), "EIS")}

    def test_rounding_noise_is_not_a_slice(self) -> None:
        # Analyst S&P 500 track, 2026-10: 99.99% stocks, 113.9% abroad.
        parts = by_label(
            fund(name="S&P500 track", stock_exposure_pct=99.99, foreign_exposure_pct=113.9)
        )
        assert parts == {LABEL_ABROAD: (pytest.approx(0.9999), "SPY")}

    def test_money_market_track_has_no_stocks(self) -> None:
        parts = by_label(fund(stock_exposure_pct=0.0, foreign_exposure_pct=0.0))
        assert parts == {LABEL_OTHER: (1.0, None)}

    def test_unreported_exposure_is_not_guessed(self) -> None:
        parts = by_label(fund(stock_exposure_pct=None, foreign_exposure_pct=None))
        assert parts == {LABEL_UNKNOWN: (1.0, None)}

    def test_missing_foreign_exposure_counts_as_israel(self) -> None:
        parts = by_label(fund(stock_exposure_pct=40.0, foreign_exposure_pct=None))
        assert parts[LABEL_ISRAEL][0] == pytest.approx(0.4)

    @pytest.mark.parametrize(
        ("name", "sub", "proxy"),
        [
            ("אנליסט מסלולית - קופת גמל להשקעה עוקב מדד S&P500", "עוקב מדד s&p 500", "SPY"),
            ("הראל השתלמות מסלול מניות חול", None, "ACWI"),
            ('מור השתלמות עוקב מדד נאסד"ק 100', None, "QQQ"),
            ("Some fund", "עוקב מדדי מניות", "ACWI"),
        ],
    )
    def test_index_tracks_use_their_index_etf(
        self, name: str, sub: str | None, proxy: str
    ) -> None:
        assert foreign_stocks_proxy(fund(name=name, sub_specialization=sub)) == proxy

    def test_proxy_tickers_are_unique_and_sorted(self) -> None:
        tickers = proxy_tickers([fund(), fund(fund_id=2, name="S&P 500 track")])
        assert tickers == ["ACWI", "EIS", "SPY"]


class TestDeriveSelection:
    PRICES = {"ACWI": 121.0, "EIS": 110.0}

    def test_nis_balance_becomes_shares_at_the_rate(self) -> None:
        selection = FundSelection(
            category="kupat_gemel_lehashkaa", fund_id=7834, amount=330_000, currency="ILS"
        )
        breakdown, holdings = derive_selection(selection, fund(), self.PRICES, usd_ils_rate=3.3)

        assert breakdown.amount_usd == pytest.approx(100_000)
        assert breakdown.usd_ils_rate == 3.3
        shares = {h.ticker: h.shares for h in holdings}
        assert shares["ACWI"] == pytest.approx(100_000 * 0.516 * 0.363 / 121.0)
        assert shares["EIS"] == pytest.approx(100_000 * 0.516 * 0.637 / 110.0)
        assert holdings[0].source.fund_name == fund().name

    def test_counted_dollars_match_the_holdings(self) -> None:
        # The old version reported coverage as mapped/total while holdings used
        # mapped alone; the two must agree.
        selection = FundSelection(
            category="kupat_gemel_lehashkaa", fund_id=7834, amount=10_000, currency="USD"
        )
        breakdown, holdings = derive_selection(selection, fund(), self.PRICES, None)

        value = sum(h.shares * self.PRICES[h.ticker] for h in holdings)
        assert breakdown.counted_usd == pytest.approx(value)
        assert breakdown.counted_usd == pytest.approx(10_000 * 0.516)
        assert breakdown.usd_ils_rate is None
        assert sum(s.amount_usd for s in breakdown.slices) == pytest.approx(10_000)

    def test_bonds_and_cash_never_become_shares(self) -> None:
        selection = FundSelection(
            category="kupat_gemel_lehashkaa", fund_id=7834, amount=10_000, currency="USD"
        )
        breakdown, holdings = derive_selection(selection, fund(), self.PRICES, None)

        other = next(s for s in breakdown.slices if s.label == LABEL_OTHER)
        assert other.shares is None
        assert other.amount_usd == pytest.approx(4_840)
        assert {h.ticker for h in holdings} == {"ACWI", "EIS"}

    def test_unpriced_proxy_is_reported_not_counted(self) -> None:
        selection = FundSelection(
            category="kupat_gemel_lehashkaa", fund_id=7834, amount=10_000, currency="USD"
        )
        breakdown, holdings = derive_selection(selection, fund(), {"ACWI": 121.0}, None)

        assert {h.ticker for h in holdings} == {"ACWI"}
        israel = next(s for s in breakdown.slices if s.label == LABEL_ISRAEL)
        assert israel.shares is None
        assert breakdown.counted_usd == pytest.approx(10_000 * 0.516 * 0.363)

    def test_nis_without_rate_raises(self) -> None:
        selection = FundSelection(
            category="kupat_gemel_lehashkaa", fund_id=7834, amount=1, currency="ILS"
        )
        with pytest.raises(ValueError):
            derive_selection(selection, fund(), self.PRICES, None)


class TestBuildCategoryCatalog:
    def test_groups_by_company_biggest_first_with_allocation(self) -> None:
        snapshot = IsraeliFundsSnapshot(
            category="keren_hishtalmut",
            source="Gemel-Net",
            report_period="2026-10",
            funds=[
                fund(fund_id=1, company="Small", total_assets_ils_m=10.0),
                fund(fund_id=2, company="Big", total_assets_ils_m=500.0),
                fund(fund_id=3, company="Big", total_assets_ils_m=900.0),
            ],
        )
        catalog = build_category_catalog(snapshot)

        assert [c.company for c in catalog.companies] == ["Big", "Small"]
        assert [f.fund_id for f in catalog.companies[0].funds] == [3, 2]
        assert catalog.companies[0].funds[0].allocation[0].proxy_ticker == "ACWI"
        assert catalog.report_period == "2026-10"
