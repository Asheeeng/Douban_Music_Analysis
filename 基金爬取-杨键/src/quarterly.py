"""基金跨季度数据：股票持仓市值、基金组合市值以及季度历史收益率。"""
from __future__ import annotations

import random
import time

import akshare as ak
import pandas as pd

from config import Settings
from src.analyzer import _unique_portfolio_holdings
from src.crawler import retry_call


def _qend(year: int, quarter: int) -> pd.Timestamp:
    """季度报告日期与实时行情日期不同。"""
    return pd.Period(year=year, quarter=quarter, freq="Q-DEC").end_time.normalize()


def _join_quarters(first: pd.DataFrame, second: pd.DataFrame, q1: int,
                   q2: int, key: str, count_col: str) -> pd.DataFrame:
    """按稳定身份键连接两季度；某季度未进入前十，不等于持仓市值为零。"""
    a = first.rename(columns={"holding_value_wan": f"q{q1}_value_wan",
                              count_col: f"q{q1}_{count_col}"}).copy()
    b = second.rename(columns={"holding_value_wan": f"q{q2}_value_wan",
                               count_col: f"q{q2}_{count_col}"}).copy()
    a[f"q{q1}_observed_in_top10"] = True
    b[f"q{q2}_observed_in_top10"] = True
    output = a.merge(b, on=key, how="outer", suffixes=("_q1", "_q2"),
                     validate="one_to_one")
    for field in ("stock_name", "fund_name", "fund_code"):
        cols = [f"{field}_q1", f"{field}_q2"]
        if all(c in output.columns for c in cols):
            output[field] = output[cols].bfill(axis=1).iloc[:, 0]
            output.drop(columns=cols, inplace=True)
    for quarter in (q1, q2):
        flag = f"q{quarter}_observed_in_top10"
        output[flag] = output[flag].eq(True)
        # 0 表示该季度未观察到它进入前十，不等于实际持仓为零。
        name = f"q{quarter}_{count_col}"
        output[name] = output[name].fillna(0).astype(int)
    v1 = pd.to_numeric(output[f"q{q1}_value_wan"], errors="coerce")
    v2 = pd.to_numeric(output[f"q{q2}_value_wan"], errors="coerce")
    output["value_change_wan"] = v2 - v1
    output["value_change_pct"] = (v2 / v1 - 1) * 100
    output.loc[v1.le(0) | v1.isna() | v2.isna(), "value_change_pct"] = float("nan")
    return output.sort_values(f"q{q2}_value_wan", ascending=False,
                              na_position="last", kind="stable").reset_index(drop=True)


def merge_stock_quarters(stock_values: pd.DataFrame, year: int,
                         quarters: tuple[int, ...]) -> pd.DataFrame:
    """根据股票代码合并每季的持有组合数和前十大持仓总市值。"""
    if stock_values.empty or len(quarters) != 2:
        return pd.DataFrame()
    q1, q2 = sorted(quarters)
    df = stock_values[stock_values["report_year"].eq(year)]
    cols = ["stock_code", "stock_name", "portfolio_count", "holding_value_wan"]
    a = df[df["report_quarter"].eq(q1)][cols]
    b = df[df["report_quarter"].eq(q2)][cols]
    if a.empty and b.empty:
        return pd.DataFrame()
    return _join_quarters(a, b, q1, q2, "stock_code", "portfolio_count")


def merge_fund_quarters(holdings: pd.DataFrame, year: int,
                        quarters: tuple[int, ...]) -> pd.DataFrame:
    """对每个投资组合，比较两季度披露的前十大持仓合计市值。"""
    if holdings.empty or len(quarters) != 2:
        return pd.DataFrame()
    q1, q2 = sorted(quarters)
    pos = _unique_portfolio_holdings(holdings)
    pos = pos[pos["report_year"].eq(year) & pos["report_quarter"].isin((q1, q2))]
    if pos.empty:
        return pd.DataFrame()
    grouped = pos.groupby(["portfolio_group", "report_quarter"]).agg(
        fund_name=("fund_name", "first"),
        fund_code=("fund_code", "first"),
        holding_value_wan=("holding_value_wan", lambda s: s.sum(min_count=1)),
        top10_stock_count=("stock_code", "nunique"),
    ).reset_index()
    cols = ["portfolio_group", "fund_name", "fund_code",
            "holding_value_wan", "top10_stock_count"]
    a = grouped[grouped["report_quarter"].eq(q1)][cols]
    b = grouped[grouped["report_quarter"].eq(q2)][cols]
    return _join_quarters(a, b, q1, q2, "portfolio_group", "top10_stock_count")


def collect_return_history(funds: pd.DataFrame, settings: Settings
                           ) -> tuple[pd.DataFrame, pd.DataFrame]:
    """通过 AKShare 按份额获取历史累计收益率序列，失败不伪造数值。"""
    rows, failures = [], []
    selected = funds[["fund_code", "fund_name"]].drop_duplicates("fund_code")
    for index, fund in enumerate(selected.itertuples(index=False), 1):
        try:
            data = retry_call(
                lambda: ak.fund_open_fund_info_em(
                    symbol=str(fund.fund_code), indicator="累计收益率走势", period="成立来"),
                retries=settings.max_retries, delay_seconds=1.0)
            if data is None or data.empty or not {"日期", "累计收益率"}.issubset(data.columns):
                raise ValueError("历史累计收益率返回为空或缺失必要字段")
            data = data[["日期", "累计收益率"]].copy()
            data["日期"] = pd.to_datetime(data["日期"], errors="coerce")
            data["累计收益率"] = pd.to_numeric(data["累计收益率"], errors="coerce")
            data = data.dropna(subset=["日期", "累计收益率"])
            data = data[data["累计收益率"].gt(-100)].drop_duplicates("日期", keep="last")
            if data.empty:
                raise ValueError("该份额无有效历史累计收益率")
            for date, rate in data.itertuples(index=False, name=None):
                rows.append({"fund_code": str(fund.fund_code),
                             "fund_name": str(fund.fund_name),
                             "date": pd.Timestamp(date).strftime("%Y-%m-%d"),
                             "since_inception_return_pct": float(rate),
                             "source": "AKShare/Eastmoney 累计收益率走势（成立来）"})
        except Exception as error:
            failures.append({"fund_code": str(fund.fund_code), "stage": "historical_returns",
                             "reason": f"{type(error).__name__}: {error}",
                             "retry_count": getattr(error, "attempts", 1)})
        if index < len(selected):
            time.sleep(random.uniform(*settings.request_gap_seconds))
    return (
        pd.DataFrame(rows, columns=["fund_code", "fund_name", "date",
                                     "since_inception_return_pct", "source"]),
        pd.DataFrame(failures, columns=["fund_code", "stage", "reason", "retry_count"]),
    )


def _as_of(data: pd.DataFrame, target: pd.Timestamp):
    """选不晚于目标日、且相隔最多 12 天的最后一条历史收益率。"""
    subset = data[data["date"].le(target)]
    if subset.empty:
        return None
    row = subset.iloc[-1]
    return row if (target - row["date"]).days <= 12 else None


def _between(start, end) -> float:
    if start is None or end is None or end["date"] <= start["date"]:
        return float("nan")
    a = 1 + float(start["since_inception_return_pct"]) / 100
    b = 1 + float(end["since_inception_return_pct"]) / 100
    return (b / a - 1) * 100 if a > 0 and b > 0 else float("nan")


def calculate_quarter_returns(funds: pd.DataFrame, history: pd.DataFrame,
                              year: int, quarters: tuple[int, ...]) -> pd.DataFrame:
    """区分实际季度收益与季末近一年收益率，并给出两个连续季度的复利。"""
    if len(quarters) != 2:
        return pd.DataFrame()
    q1, q2 = sorted(quarters)
    records = []
    for fund in funds[["fund_code", "fund_name"]].drop_duplicates("fund_code").itertuples(index=False):
        part = history[history["fund_code"].eq(str(fund.fund_code))].copy() if not history.empty else pd.DataFrame()
        if not part.empty:
            part["date"] = pd.to_datetime(part["date"], errors="coerce")
            part["since_inception_return_pct"] = pd.to_numeric(
                part["since_inception_return_pct"], errors="coerce")
            part = part.dropna(subset=["date", "since_inception_return_pct"]).sort_values("date")
        row = {"fund_code": str(fund.fund_code), "fund_name": str(fund.fund_name),
               "data_source": "成立以来累计收益率走势图，区间指数比值（估算）"}
        for quarter in (q1, q2):
            end_date = _qend(year, quarter)
            base_date = _qend(year - 1, 4) if quarter == 1 else _qend(year, quarter - 1)
            year_ago = end_date - pd.DateOffset(years=1)
            start = _as_of(part, base_date) if not part.empty else None
            end = _as_of(part, end_date) if not part.empty else None
            trailing_start = _as_of(part, year_ago) if not part.empty else None
            row[f"q{quarter}_return_pct"] = _between(start, end)
            row[f"q{quarter}_trailing_1y_pct"] = _between(trailing_start, end)
            row[f"q{quarter}_period_start_actual"] = (
                start["date"].strftime("%Y-%m-%d") if start is not None else pd.NA)
            row[f"q{quarter}_period_end_actual"] = (
                end["date"].strftime("%Y-%m-%d") if end is not None else pd.NA)
        a, b = row[f"q{q1}_return_pct"], row[f"q{q2}_return_pct"]
        row["combined_two_quarters_pct"] = (
            ((1 + a / 100) * (1 + b / 100) - 1) * 100
            if q2 == q1 + 1 and pd.notna(a) and pd.notna(b) else float("nan"))
        a, b = row[f"q{q1}_trailing_1y_pct"], row[f"q{q2}_trailing_1y_pct"]
        row["trailing_1y_change_pp"] = b - a if pd.notna(a) and pd.notna(b) else float("nan")
        records.append(row)
    return pd.DataFrame(records)
