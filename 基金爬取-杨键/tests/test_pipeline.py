"""Small in-memory unit fixtures; these are not represented as live source data."""
import tempfile
import unittest
from pathlib import Path

import pandas as pd

from config import Settings
from src.analyzer import analyze
from src.cleaner import clean_funds, clean_holdings, parse_fund_size_yi
from src.crawler import RetryError, normalize_code, retry_call
from src.visualizer import generate_all


class PipelineTests(unittest.TestCase):
    def setUp(self):
        self.settings = Settings(year=2026, quarters=(1, 2), fetch_live_quotes=False)
        self.funds_raw = pd.DataFrame([
            {"fund_code": "d000001", "fund_name": "示例组合A", "near_1y_return_pct": "12.5%",
             "fund_size_text": "1.20亿元（截止至：2026-06-30）", "source_date": "2026-06-30"},
            {"fund_code": "000002", "fund_name": "示例组合C", "near_1y_return_pct": "11%",
             "fund_size_text": "0.80亿元（截止至：2026-06-30）", "source_date": "2026-06-30"},
            {"fund_code": "000003", "fund_name": "其他组合", "near_1y_return_pct": "8%",
             "fund_size_text": "5000万元（截止至：2026-06-30）", "source_date": "2026-06-30"},
        ])
        self.holdings_raw = pd.DataFrame([
            {"fund_code": "000001", "fund_name": "示例组合A", "fund_report_date": "2026-03-31",
             "report_year": 2026, "report_quarter": 1, "holding_rank": 1,
             "stock_code": "000777", "stock_name": "测试股票甲", "holding_pct": "5%",
             "holding_shares_wan": "2", "holding_value_wan": "100"},
            {"fund_code": "000002", "fund_name": "示例组合C", "fund_report_date": "2026-03-31",
             "report_year": 2026, "report_quarter": 1, "holding_rank": 1,
             "stock_code": "000777", "stock_name": "测试股票甲", "holding_pct": "5.1%",
             "holding_shares_wan": "2.2", "holding_value_wan": "110"},
            {"fund_code": "000003", "fund_name": "其他组合", "fund_report_date": "2026-03-31",
             "report_year": 2026, "report_quarter": 1, "holding_rank": 1,
             "stock_code": "000777", "stock_name": "测试股票甲", "holding_pct": "8%",
             "holding_shares_wan": "3", "holding_value_wan": "90"},
            {"fund_code": "000001", "fund_name": "示例组合A", "fund_report_date": "2026-06-30",
             "report_year": 2026, "report_quarter": 2, "holding_rank": 1,
             "stock_code": "000777", "stock_name": "测试股票甲", "holding_pct": "4%",
             "holding_shares_wan": "2.1", "holding_value_wan": "120"},
            {"fund_code": "000002", "fund_name": "示例组合C", "fund_report_date": "2026-06-30",
             "report_year": 2026, "report_quarter": 2, "holding_rank": 1,
             "stock_code": "000777", "stock_name": "测试股票甲", "holding_pct": "4.1%",
             "holding_shares_wan": "2.2", "holding_value_wan": "118"},
            {"fund_code": "000003", "fund_name": "其他组合", "fund_report_date": "2026-06-30",
             "report_year": 2026, "report_quarter": 2, "holding_rank": 1,
             "stock_code": "000888", "stock_name": "测试股票乙", "holding_pct": "9%",
             "holding_shares_wan": "3.1", "holding_value_wan": "100"},
            {"fund_code": "000001", "fund_name": "示例组合A", "fund_report_date": "2025-12-31",
             "report_year": 2025, "report_quarter": 4, "holding_rank": 1,
             "stock_code": "000999", "stock_name": "越界股票", "holding_pct": "1%",
             "holding_shares_wan": "1", "holding_value_wan": "1"},
            {"fund_code": "000003", "fund_name": "其他组合", "fund_report_date": "2026-03-31",
             "report_year": 2026, "report_quarter": 2, "holding_rank": 2,
             "stock_code": "000998", "stock_name": "日期不匹配股票", "holding_pct": "1%",
             "holding_shares_wan": "1", "holding_value_wan": "1"},
        ])

    def test_code_and_size_normalization(self):
        self.assertEqual(normalize_code("d000045"), "000045")
        self.assertEqual(normalize_code(45), "000045")
        self.assertAlmostEqual(parse_fund_size_yi("5000万元"), 0.5)
        self.assertTrue(pd.isna(parse_fund_size_yi("未知")))

    def test_cleaning_filters_quarters_deduplicates_and_preserves_missing(self):
        funds = clean_funds(self.funds_raw)
        holdings, quality = clean_holdings(self.holdings_raw, self.settings)
        self.assertTrue(funds.loc[0, "fund_code"].startswith("0"))
        self.assertEqual(set(holdings["report_quarter"]), {1, 2})
        self.assertEqual(quality["out_of_scope_rows"], 2)
        self.assertEqual(quality["report_date_mismatch_rows"], 1)
        self.assertTrue(pd.isna(holdings.loc[holdings["stock_code"] == "000777", "current_price_cny"]).all())
        self.assertEqual(int(holdings.duplicated(["fund_code", "fund_report_date", "stock_code"]).sum()), 0)
        self.assertEqual(funds.loc[0, "portfolio_group"], funds.loc[1, "portfolio_group"])

    def test_analysis_collapses_a_c_share_classes_and_separates_quarters(self):
        funds = clean_funds(self.funds_raw)
        holdings, _ = clean_holdings(self.holdings_raw, self.settings)
        result = analyze(funds, holdings)
        hot = result["hot_stocks"].set_index("stock_code")
        self.assertEqual(int(hot.loc["000777", "portfolio_count"]), 2)
        q1_value = result["stock_values"].query("report_quarter == 1 and stock_code == '000777'")["holding_value_wan"].iloc[0]
        self.assertAlmostEqual(q1_value, 200.0)
        self.assertEqual(result["meta"]["comparison_portfolios"], 2)
        self.assertEqual(len(result["fund_size_return"]), 2)
        selected = result["top_funds"].set_index("portfolio_group")
        self.assertEqual(selected.loc["name:示例组合", "fund_code"], "000001")

    def test_retry_count_is_bounded_and_reported(self):
        calls = []
        def fail():
            calls.append(1)
            raise OSError("offline")
        with self.assertRaises(RetryError) as context:
            retry_call(fail, retries=3)
        self.assertEqual(len(calls), 3)
        self.assertEqual(context.exception.attempts, 3)

    def test_size_return_analysis_excludes_misaligned_dates(self):
        funds = clean_funds(self.funds_raw)
        funds["source_date"] = "2026-11-05"
        holdings, _ = clean_holdings(self.holdings_raw, self.settings)
        result = analyze(funds, holdings)
        self.assertTrue(result["fund_size_return"].empty)
        self.assertEqual(result["meta"]["size_return_time_mismatch_excluded"], 2)
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            generate_all(result, root / "html", root / "png", scope="test")
            html = (root / "html/fund_size_vs_return.html").read_text(encoding="utf-8")
            self.assertIn("日期不一致，已排除", html)

    def test_all_six_chart_pairs_are_written(self):
        funds = clean_funds(self.funds_raw)
        holdings, _ = clean_holdings(self.holdings_raw, self.settings)
        result = analyze(funds, holdings)
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            outputs = generate_all(result, root / "html", root / "png", scope="2026 Q1/Q2 test fixtures")
            self.assertEqual(len(outputs), 6)
            self.assertEqual(len(list((root / "html").glob("*.html"))), 6)
            self.assertEqual(len(list((root / "png").glob("*.png"))), 6)
            self.assertTrue(all(path.stat().st_size > 0 for pair in outputs for path in pair))


if __name__ == "__main__":
    unittest.main()
