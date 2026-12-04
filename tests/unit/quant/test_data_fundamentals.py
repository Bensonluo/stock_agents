"""Unit tests for point-in-time CN fundamental data, TTM construction, and market caps."""

from __future__ import annotations

import pandas as pd
import pytest

from app.config import settings
from app.quant.data.fundamentals import (
    FUNDAMENTAL_FIELDS,
    FundamentalRecord,
    SymbolValuationHistory,
    align_fundamentals_to_panel,
    parse_baidu_market_cap,
    parse_eastmoney_financials,
    parse_eastmoney_valuations,
    to_eastmoney_secucode,
)
from app.quant.data.fundamentals_fetcher import (
    clear_fundamentals_cache,
    fetch_cn_fundamentals_and_valuations,
)


def _sample_records() -> list[FundamentalRecord]:
    """Build a multi-year filing sequence with explicit period_end and notice_date."""
    return [
        # FY 2023 annual report, announced 2024-03-20
        FundamentalRecord(
            symbol="600519",
            period_end=pd.Timestamp("2023-12-31"),
            notice_date=pd.Timestamp("2024-03-20"),
            report_quarter=4,
            revenue=150.0e9,
            net_profit=74.0e9,
            deducted_net_profit=73.5e9,
            operating_cash_flow=66.0e9,
            book_equity=215.0e9,
            debt_to_asset=0.19,
            gross_margin=0.92,
            net_margin=0.51,
            roe_ytd=0.34,
            revenue_yoy=0.18,
            net_profit_yoy=0.19,
        ),
        # Q1 2024, announced 2024-04-26
        FundamentalRecord(
            symbol="600519",
            period_end=pd.Timestamp("2024-03-31"),
            notice_date=pd.Timestamp("2024-04-26"),
            report_quarter=1,
            revenue=46.0e9,
            net_profit=24.0e9,
            deducted_net_profit=23.9e9,
            operating_cash_flow=10.0e9,
            book_equity=240.0e9,
            debt_to_asset=0.17,
            gross_margin=0.925,
            net_margin=0.52,
            roe_ytd=0.105,
            revenue_yoy=0.18,
            net_profit_yoy=0.16,
        ),
        # Q1 2023 (needed to form Q1 2024 TTM), announced 2023-04-25
        FundamentalRecord(
            symbol="600519",
            period_end=pd.Timestamp("2023-03-31"),
            notice_date=pd.Timestamp("2023-04-25"),
            report_quarter=1,
            revenue=39.0e9,
            net_profit=20.0e9,
            deducted_net_profit=19.9e9,
            operating_cash_flow=8.0e9,
            book_equity=200.0e9,
            debt_to_asset=0.20,
            gross_margin=0.918,
            net_margin=0.51,
            roe_ytd=0.10,
            revenue_yoy=0.20,
            net_profit_yoy=0.20,
        ),
        # H1 2024, announced Saturday 2024-08-10 (lag 1d -> Sunday 2024-08-11 -> Mon 2024-08-12)
        FundamentalRecord(
            symbol="600519",
            period_end=pd.Timestamp("2024-06-30"),
            notice_date=pd.Timestamp("2024-08-10"),
            report_quarter=2,
            revenue=83.0e9,
            net_profit=41.0e9,
            deducted_net_profit=40.8e9,
            operating_cash_flow=36.0e9,
            book_equity=220.0e9,
            debt_to_asset=0.18,
            gross_margin=0.919,
            net_margin=0.50,
            roe_ytd=0.18,
            revenue_yoy=0.17,
            net_profit_yoy=0.15,
        ),
        # H1 2023, announced 2023-08-03
        FundamentalRecord(
            symbol="600519",
            period_end=pd.Timestamp("2023-06-30"),
            notice_date=pd.Timestamp("2023-08-03"),
            report_quarter=2,
            revenue=71.0e9,
            net_profit=36.0e9,
            deducted_net_profit=35.8e9,
            operating_cash_flow=30.0e9,
            book_equity=195.0e9,
            debt_to_asset=0.21,
            gross_margin=0.915,
            net_margin=0.50,
            roe_ytd=0.17,
            revenue_yoy=0.19,
            net_profit_yoy=0.20,
        ),
    ]


class TestSymbolNormalizationAndParsers:
    def test_to_eastmoney_secucode_handles_all_cn_boards_and_rejects_non_cn(self):
        assert to_eastmoney_secucode("600519") == "600519.SH"
        assert to_eastmoney_secucode("600519.SS") == "600519.SH"
        assert to_eastmoney_secucode("600519.SH") == "600519.SH"
        assert to_eastmoney_secucode("688981") == "688981.SH"
        assert to_eastmoney_secucode("000001") == "000001.SZ"
        assert to_eastmoney_secucode("300750.sz") == "300750.SZ"
        assert to_eastmoney_secucode("830799") == "830799.BJ"
        assert to_eastmoney_secucode("430047") == "430047.BJ"
        assert to_eastmoney_secucode("920001") == "920001.BJ"
        assert to_eastmoney_secucode("AAPL") is None
        assert to_eastmoney_secucode("0700.HK") is None

    def test_parse_eastmoney_financials_computes_split_proof_book_equity_and_ocf(self):
        # Mirrors CATL's 1.8x split on 2023-04-26: BPS/MGJYXJJE on 2023-03-31 are pre-split,
        # while post-split shares double after 2023-04-26. Book equity must use shares at period_end.
        shares = pd.Series(
            [2.4425e9, 4.3963e9],
            index=pd.to_datetime(["2023-03-31", "2023-06-30"]),
            dtype=float,
        )
        raw = pd.DataFrame(
            [
                {
                    "REPORT_DATE": "2023-06-30 00:00:00",
                    "REPORT_TYPE": "中报",
                    "NOTICE_DATE": "2023-07-26 00:00:00",
                    "UPDATE_DATE": "2024-07-27 00:00:00",
                    "BPS": 38.71879,
                    "MGJYXJJE": 8.432188,
                    "TOTALOPERATEREVE": 189.246e9,
                    "PARENTNETPROFIT": 20.717e9,
                    "KCFJCXSYJLR": 17.55e9,
                    "TOTALOPERATEREVETZ": 67.52,
                    "PARENTNETPROFITTZ": 153.64,
                    "ROEJQ": 12.31,
                    "XSJLL": 11.35,
                    "XSMLL": 21.63,
                    "ZCFZL": 68.5,
                },
                {
                    "REPORT_DATE": "2023-03-31 00:00:00",
                    "REPORT_TYPE": "一季报",
                    "NOTICE_DATE": "2023-04-21 00:00:00",
                    "UPDATE_DATE": "2023-04-21 00:00:00",
                    "BPS": 76.931767,
                    "MGJYXJJE": 8.583891,
                    "TOTALOPERATEREVE": 89.038e9,
                    "PARENTNETPROFIT": 9.822e9,
                    "KCFJCXSYJLR": 7.80e9,
                    "TOTALOPERATEREVETZ": 82.91,
                    "PARENTNETPROFITTZ": 557.97,
                    "ROEJQ": 5.80,
                    "XSJLL": 11.40,
                    "XSMLL": None,  # Bank/insurer style missing gross margin
                    "ZCFZL": 69.2,
                },
            ]
        )

        records = parse_eastmoney_financials("300750", raw, total_shares=shares)
        assert len(records) == 2
        q1, h1 = sorted(records, key=lambda r: r.period_end)

        assert q1.report_quarter == 1
        assert q1.book_equity == pytest.approx(76.931767 * 2.4425e9, rel=1e-6)
        assert q1.operating_cash_flow == pytest.approx(8.583891 * 2.4425e9, rel=1e-6)
        assert q1.gross_margin is None
        assert q1.net_margin == pytest.approx(0.1140)
        assert q1.debt_to_asset == pytest.approx(0.692)
        assert q1.revenue_yoy == pytest.approx(0.8291)

        assert h1.report_quarter == 2
        assert h1.book_equity == pytest.approx(38.71879 * 4.3963e9, rel=1e-6)
        assert h1.gross_margin == pytest.approx(0.2163)
        assert h1.update_date == pd.Timestamp("2024-07-27")

    def test_parse_valuations_and_baidu_fallback(self):
        em_df = pd.DataFrame(
            {
                "数据日期": ["2024-01-03", "2024-01-02"],
                "总市值": [2.15e12, 2.10e12],
                "总股本": [1.256e9, 1.256e9],
            }
        )
        val = parse_eastmoney_valuations("600519", em_df)
        assert val.source == "eastmoney"
        assert list(val.market_cap.index) == list(pd.to_datetime(["2024-01-02", "2024-01-03"]))
        assert val.market_cap.iloc[0] == pytest.approx(2.10e12)
        assert val.total_shares is not None
        assert val.total_shares.iloc[-1] == pytest.approx(1.256e9)

        baidu_df = pd.DataFrame({"date": ["2024-01-02", "2024-01-03"], "value": [21000.0, 21500.0]})
        fb = parse_baidu_market_cap("600519", baidu_df)
        assert fb.source == "baidu"
        assert fb.market_cap.iloc[0] == pytest.approx(2.10e12)
        assert fb.total_shares is None


class TestPointInTimeAlignmentAndTTM:
    def test_pit_alignment_enforces_notice_lag_and_computes_exact_ttm(self):
        dates = pd.bdate_range("2024-03-18", "2024-08-15")
        aligned = align_fundamentals_to_panel(
            dates=dates,
            symbols=("600519",),
            records_by_symbol={"600519": _sample_records()},
            lag_days=1,
        )
        assert set(aligned.keys()) == set(FUNDAMENTAL_FIELDS)

        ni = aligned["ni_ttm"]["600519"]
        rev = aligned["revenue_ttm"]["600519"]
        ocf = aligned["ocf_ttm"]["600519"]
        bv = aligned["book_equity"]["600519"]
        roe = aligned["roe_ttm"]["600519"]

        # 2024-03-20 is FY2023 notice_date; with lag_days=1, FY2023 is NOT yet visible on 03-20!
        # Latest visible filing before 2024-03-21 is H1 2023 (no FY2022 available -> TTM is NaN,
        # while point-in-time balance-sheet book_equity from H1 2023 IS visible).
        assert pd.isna(ni.loc["2024-03-20"])
        assert bv.loc["2024-03-20"] == pytest.approx(195.0e9)

        # On 2024-03-21 (notice_date + 1d), FY2023 annual report becomes visible directly.
        assert ni.loc["2024-03-21"] == pytest.approx(74.0e9)
        assert rev.loc["2024-03-21"] == pytest.approx(150.0e9)
        assert ocf.loc["2024-03-21"] == pytest.approx(66.0e9)
        assert bv.loc["2024-03-21"] == pytest.approx(215.0e9)
        assert roe.loc["2024-03-21"] == pytest.approx(74.0e9 / 215.0e9)

        # Q1 2024 announced 2024-04-26 -> still FY2023 on 04-26, updates on Monday 2024-04-29.
        assert ni.loc["2024-04-26"] == pytest.approx(74.0e9)
        # Q1 2024 TTM = 24B (Q1 24) + 74B (FY 23) - 20B (Q1 23) = 78B
        assert ni.loc["2024-04-29"] == pytest.approx(78.0e9)
        assert rev.loc["2024-04-29"] == pytest.approx(46.0e9 + 150.0e9 - 39.0e9)
        assert ocf.loc["2024-04-29"] == pytest.approx(10.0e9 + 66.0e9 - 8.0e9)
        assert bv.loc["2024-04-29"] == pytest.approx(240.0e9)

        # H1 2024 announced Sat 2024-08-10 (effective Sun 08-11) -> NOT on Fri 08-09, visible Mon 08-12.
        assert ni.loc["2024-08-09"] == pytest.approx(78.0e9)
        # H1 2024 TTM = 41B (H1 24) + 74B (FY 23) - 36B (H1 23) = 79B
        assert ni.loc["2024-08-12"] == pytest.approx(79.0e9)

    def test_ttm_does_not_leak_unannounced_prior_annual_when_q1_arrives_first(self):
        # Edge case: Q1 2024 announced 2024-04-20 BEFORE FY 2023 announced 2024-04-25.
        # Between 04-21 and 04-25, FY 2023 is NOT visible yet -> TTM must be NaN (never leak FY2023).
        recs = [
            FundamentalRecord(
                symbol="000001",
                period_end=pd.Timestamp("2023-03-31"),
                notice_date=pd.Timestamp("2023-04-20"),
                report_quarter=1,
                net_profit=10.0e9,
                book_equity=100.0e9,
            ),
            FundamentalRecord(
                symbol="000001",
                period_end=pd.Timestamp("2024-03-31"),
                notice_date=pd.Timestamp("2024-04-20"),
                report_quarter=1,
                net_profit=12.0e9,
                book_equity=115.0e9,
            ),
            FundamentalRecord(
                symbol="000001",
                period_end=pd.Timestamp("2023-12-31"),
                notice_date=pd.Timestamp("2024-04-25"),
                report_quarter=4,
                net_profit=40.0e9,
                book_equity=110.0e9,
            ),
        ]
        dates = pd.bdate_range("2024-04-18", "2024-04-30")
        aligned = align_fundamentals_to_panel(dates, ("000001",), {"000001": recs}, lag_days=1)
        ni = aligned["ni_ttm"]["000001"]

        # On 2024-04-22..25: Q1 2024 is visible, FY 2023 is NOT -> TTM must remain NaN!
        assert pd.isna(ni.loc["2024-04-22"])
        assert pd.isna(ni.loc["2024-04-25"])
        # On 2024-04-26 (FY 2023 becomes visible): Q1 2024 is still latest period, and now FY 2023
        # + Q1 2023 are both visible -> TTM = 12 + 40 - 10 = 42B!
        assert ni.loc["2024-04-26"] == pytest.approx(42.0e9)

    def test_future_filing_injection_never_alters_historical_values(self):
        dates = pd.bdate_range("2024-01-02", "2024-06-28")
        base_records = _sample_records()
        with_future = [
            *base_records,
            FundamentalRecord(
                symbol="600519",
                period_end=pd.Timestamp("2024-03-31"),
                notice_date=pd.Timestamp("2024-07-15"),  # Later amendment after cutoff
                report_quarter=1,
                revenue=999.0e9,
                net_profit=999.0e9,
                book_equity=999.0e9,
            ),
        ]
        base = align_fundamentals_to_panel(dates, ("600519",), {"600519": base_records})
        amended = align_fundamentals_to_panel(dates, ("600519",), {"600519": with_future})

        for field_name in FUNDAMENTAL_FIELDS:
            pd.testing.assert_frame_equal(base[field_name], amended[field_name])

        # Prefix slicing invariance
        cutoff = pd.Timestamp("2024-05-15")
        short_dates = dates[dates <= cutoff]
        short = align_fundamentals_to_panel(short_dates, ("600519",), {"600519": base_records})
        for field_name in FUNDAMENTAL_FIELDS:
            pd.testing.assert_frame_equal(base[field_name].loc[short_dates], short[field_name])

    def test_newer_filing_with_missing_field_does_not_carry_stale_prior_value(self):
        # Regression: insurers/banks can have a legacy gross_margin in an old filing and
        # None in later filings; later bars must expose NaN instead of carrying stale data.
        recs = [
            FundamentalRecord(
                symbol="601318",
                period_end=pd.Timestamp("2022-12-31"),
                notice_date=pd.Timestamp("2023-03-20"),
                report_quarter=4,
                net_profit=100.0e9,
                gross_margin=0.25,
            ),
            FundamentalRecord(
                symbol="601318",
                period_end=pd.Timestamp("2023-12-31"),
                notice_date=pd.Timestamp("2024-03-20"),
                report_quarter=4,
                net_profit=120.0e9,
                gross_margin=None,
            ),
        ]
        dates = pd.bdate_range("2024-03-18", "2024-03-26")
        aligned = align_fundamentals_to_panel(dates, ("601318",), {"601318": recs}, lag_days=1)
        gm = aligned["gross_margin"]["601318"]
        assert gm.loc["2024-03-20"] == pytest.approx(0.25)
        assert pd.isna(gm.loc["2024-03-21"])
        assert pd.isna(gm.loc["2024-03-26"])


class TestAsyncFundamentalsFetcher:
    @pytest.mark.asyncio
    async def test_respects_akshare_enabled_false_gate(self, monkeypatch):
        clear_fundamentals_cache()
        called = {"em": 0, "val": 0}
        monkeypatch.setattr(settings, "akshare_enabled", False)

        def _should_not_run(_sym: str) -> pd.DataFrame:
            called["em"] += 1
            return pd.DataFrame()

        bundle = await fetch_cn_fundamentals_and_valuations(
            ["600519"],
            financials_fn=_should_not_run,
            valuations_fn=_should_not_run,
            use_cache=False,
        )
        assert called["em"] == 0
        assert bundle.records_by_symbol == {}
        assert bundle.valuations_by_symbol == {}
        assert bundle.failed_symbols == []

    @pytest.mark.asyncio
    async def test_retries_transient_error_falls_back_to_baidu_and_uses_disk_cache(
        self, monkeypatch, tmp_path
    ):
        clear_fundamentals_cache()
        monkeypatch.setattr(settings, "akshare_enabled", True)

        attempts = {"fin": 0, "val": 0, "baidu": 0}

        def _flaky_fin(secucode: str) -> pd.DataFrame:
            attempts["fin"] += 1
            if secucode == "600519.SH" and attempts["fin"] == 1:
                raise ConnectionError("RemoteDisconnected")
            if secucode == "000001.SZ":
                raise RuntimeError("upstream unavailable")
            return pd.DataFrame(
                [
                    {
                        "REPORT_DATE": "2024-12-31 00:00:00",
                        "REPORT_TYPE": "年报",
                        "NOTICE_DATE": "2025-03-20 00:00:00",
                        "UPDATE_DATE": "2025-06-01 00:00:00",  # > 30d later -> triggers restatement count
                        "BPS": 200.0,
                        "MGJYXJJE": 50.0,
                        "TOTALOPERATEREVE": 170.0e9,
                        "PARENTNETPROFIT": 85.0e9,
                        "KCFJCXSYJLR": 84.5e9,
                        "TOTALOPERATEREVETZ": 15.0,
                        "PARENTNETPROFITTZ": 16.0,
                        "ROEJQ": 33.0,
                        "XSJLL": 50.0,
                        "XSMLL": 91.0,
                        "ZCFZL": 18.0,
                    }
                ]
            )

        def _failing_val(_code: str) -> pd.DataFrame:
            attempts["val"] += 1
            raise ConnectionError("em value blocked")

        def _baidu_val(code: str) -> pd.DataFrame:
            attempts["baidu"] += 1
            if code != "600519":
                return pd.DataFrame()
            return pd.DataFrame({"date": ["2025-03-21", "2025-03-24"], "value": [19000.0, 19200.0]})

        bundle = await fetch_cn_fundamentals_and_valuations(
            ["600519", "000001", "AAPL"],
            financials_fn=_flaky_fin,
            valuations_fn=_failing_val,
            baidu_mcap_fn=_baidu_val,
            request_pause_sec=0.0,
            max_retries=2,
            cache_dir=tmp_path,
        )

        assert "600519" in bundle.records_by_symbol
        assert "600519" in bundle.valuations_by_symbol
        assert bundle.valuations_by_symbol["600519"].source == "baidu"
        assert "000001" in bundle.failed_symbols
        assert "AAPL" not in bundle.failed_symbols  # Non-CN cleanly skipped
        assert bundle.restated_records_count == 1
        assert "latest-reported" in bundle.restatement_caveat

        # Clear in-memory cache and confirm disk cache serves 600519 with zero extra network calls.
        clear_fundamentals_cache()
        before_fin = attempts["fin"]
        cached_bundle = await fetch_cn_fundamentals_and_valuations(
            ["600519"],
            financials_fn=_flaky_fin,
            valuations_fn=_failing_val,
            baidu_mcap_fn=_baidu_val,
            request_pause_sec=0.0,
            cache_dir=tmp_path,
        )
        assert attempts["fin"] == before_fin
        assert len(cached_bundle.records_by_symbol["600519"]) == 1
        assert isinstance(cached_bundle.valuations_by_symbol["600519"], SymbolValuationHistory)
