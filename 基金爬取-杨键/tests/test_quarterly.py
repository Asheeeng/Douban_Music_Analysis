"""FundScope V1.1 跨季度计算的离线单元测试（并非真实行情）。"""
import unittest
from unittest.mock import patch

import pandas as pd

from config import Settings
from src.quarterly import (merge_stock_quarters, merge_fund_quarters,
                           calculate_quarter_returns, collect_return_history)


class QuarterlyTests(unittest.TestCase):
    def test_stock_code_merge(self):
        frame = pd.DataFrame([
            {"report_year":2026,"report_quarter":1,"stock_code":"000100",
             "stock_name":"甲","portfolio_count":2,"holding_value_wan":90},
            {"report_year":2026,"report_quarter":1,"stock_code":"000200",
             "stock_name":"乙","portfolio_count":1,"holding_value_wan":50},
            {"report_year":2026,"report_quarter":2,"stock_code":"000200",
             "stock_name":"乙","portfolio_count":2,"holding_value_wan":60},
            {"report_year":2026,"report_quarter":2,"stock_code":"000100",
             "stock_name":"甲","portfolio_count":3,"holding_value_wan":108},
            {"report_year":2026,"report_quarter":2,"stock_code":"000300",
             "stock_name":"丙","portfolio_count":1,"holding_value_wan":10},
        ])
        result = merge_stock_quarters(frame,2026,(1,2)).set_index("stock_code")
        self.assertEqual(len(result),3)
        self.assertAlmostEqual(result.loc["000100","value_change_pct"],20.0)
        self.assertEqual(result.loc["000200","q1_value_wan"],50)
        self.assertEqual(result.loc["000200","q2_value_wan"],60)
        self.assertTrue(pd.isna(result.loc["000300","q1_value_wan"]))
        self.assertFalse(result.loc["000300","q1_observed_in_top10"])

    def test_fund_ac_dedup(self):
        frame = pd.DataFrame([
            {"portfolio_group":"name:测试","fund_code":"000111","fund_name":"测试A",
             "report_year":2026,"report_quarter":1,"stock_code":"000001","holding_value_wan":100},
            {"portfolio_group":"name:测试","fund_code":"000112","fund_name":"测试C",
             "report_year":2026,"report_quarter":1,"stock_code":"000001","holding_value_wan":110},
            {"portfolio_group":"name:测试","fund_code":"000111","fund_name":"测试A",
             "report_year":2026,"report_quarter":2,"stock_code":"000001","holding_value_wan":120},
        ])
        row=merge_fund_quarters(frame,2026,(1,2)).iloc[0]
        self.assertEqual(row["q1_value_wan"],110)
        self.assertEqual(row["q2_value_wan"],120)

    def test_quarter_returns_compound(self):
        funds=pd.DataFrame([{"fund_code":"000001","fund_name":"甲"}])
        values=[("2025-03-31",0),("2025-06-30",1),("2025-12-31",10),
                ("2026-03-31",21),("2026-06-30",14.95)]
        history=pd.DataFrame([
            {"fund_code":"000001","date":day,"since_inception_return_pct":v}
            for day,v in values])
        result=calculate_quarter_returns(funds,history,2026,(1,2)).iloc[0]
        self.assertAlmostEqual(result["q1_return_pct"],10)
        self.assertAlmostEqual(result["q2_return_pct"],-5)
        self.assertAlmostEqual(result["combined_two_quarters_pct"],4.5)
        self.assertAlmostEqual(result["q1_trailing_1y_pct"],21)

    def test_missing_baseline_is_nan(self):
        funds=pd.DataFrame([{"fund_code":"000001","fund_name":"甲"}])
        history=pd.DataFrame([{"fund_code":"000001","date":"2026-06-30",
                               "since_inception_return_pct":10}])
        result=calculate_quarter_returns(funds,history,2026,(1,2)).iloc[0]
        self.assertTrue(pd.isna(result["q1_return_pct"]))
        self.assertTrue(pd.isna(result["q2_trailing_1y_pct"]))

    @patch("src.quarterly.ak.fund_open_fund_info_em")
    def test_history_failure_is_recorded(self, api):
        api.side_effect=ValueError("接口不可用")
        funds=pd.DataFrame([{"fund_code":"000001","fund_name":"甲"}])
        config=Settings(max_retries=1,request_gap_seconds=(0,0))
        history, failures=collect_return_history(funds,config)
        self.assertTrue(history.empty)
        self.assertEqual(len(failures),1)


if __name__=="__main__":
    unittest.main()
