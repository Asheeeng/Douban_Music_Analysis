"""Pandas normalization, quarter filtering, deduplication and quality checks."""
# FundScope 教学注释：按函数职责阅读；本次保留全部已有业务语句。
from __future__ import annotations

import re

import pandas as pd

from config import Settings
from src.crawler import normalize_code

PERCENT_COLUMNS = [
    "daily_change_pct", "near_1w_pct", "near_1m_pct", "near_3m_pct",
    "near_6m_pct", "near_1y_return_pct", "near_2y_pct", "near_3y_pct",
    "year_to_date_pct", "since_inception_pct", "holding_pct", "current_change_pct",
]


# 将收益率等字段转成数值，不能把缺失值当零。
def parse_number(value: object) -> float:
    """Parse a numeric field while preserving missing data as NaN, never zero."""
    if value is None or pd.isna(value):
        return float("nan")
    text = str(value).strip().replace(",", "").replace("%", "")
    if not text or text.lower() in {"nan", "none", "null", "-", "--", "—", "暂无"}:
        return float("nan")
    try:
        return float(text)
    except ValueError:
        return float("nan")


# 识别金额单位并统一换算为亿元。
def parse_fund_size_yi(value: object) -> float:
    """Convert an explicitly unit-tagged fund size to 亿元; unknown units stay missing."""
    if value is None or pd.isna(value):
        return float("nan")
    text = str(value).replace(",", "").replace("\r", " ").replace("\n", " ").strip()
    match = re.search(r"([-+]?\d+(?:\.\d+)?)\s*(亿元|亿|万元|万|元)", text)
    if not match:
        return float("nan")
    amount = float(match.group(1))
    unit = match.group(2)
    if unit in {"亿元", "亿"}:
        return amount
    if unit in {"万元", "万"}:
        return amount / 10000
    return amount / 100000000


# 解析基金规模披露截止日，不猜测缺失日期。
def parse_fund_size_date(value: object) -> str | float:
    """Read a fund-size as-of date when the source includes one; do not infer a date."""
    if value is None or pd.isna(value):
        return float("nan")
    match = re.search(r"(20\d{2})[-年/](\d{1,2})[-月/](\d{1,2})", str(value))
    if not match:
        return float("nan")
    year, month, day = map(int, match.groups())
    try:
        return pd.Timestamp(year=year, month=month, day=day).strftime("%Y-%m-%d")
    except ValueError:
        return float("nan")


# 依据明确的 A/C 名称后缀归并可能相同的投资组合。
def portfolio_group(name: object, code: object) -> str:
    """Group only explicit A/C share-class suffixes; otherwise keep code-level identity."""
    if name is None or pd.isna(name) or not str(name).strip():
        return f"code:{normalize_code(code)}"
    value = re.sub(r"\s+", "", str(name))
    base = re.sub(r"(?:[._\-]?[AC])$", "", value, flags=re.IGNORECASE)
    return f"name:{base}" if base != value else f"name:{value}"


# 清理基金代码、收益、规模及份额组信息。
def clean_funds(frame: pd.DataFrame) -> pd.DataFrame:
    funds = frame.copy()
    if "fund_code" not in funds:
        funds["fund_code"] = pd.Series(dtype="string")
    funds["fund_code"] = funds["fund_code"].map(normalize_code).astype("string")
    if "fund_name" not in funds:
        funds["fund_name"] = pd.Series(dtype="string")
    for column in PERCENT_COLUMNS:
        if column in funds:
            funds[column] = funds[column].map(parse_number)
    if "fund_size_text" in funds:
        funds["fund_size_text"] = funds["fund_size_text"].map(
            lambda value: re.sub(r"\s+", " ", str(value)).strip()
            if value is not None and not pd.isna(value) else pd.NA
        )
        funds["fund_size_yi"] = funds["fund_size_text"].map(parse_fund_size_yi)
        funds["fund_size_as_of_date"] = funds["fund_size_text"].map(parse_fund_size_date)
    elif "fund_size_yi" not in funds:
        funds["fund_size_yi"] = float("nan")
        funds["fund_size_as_of_date"] = float("nan")
    for column in ("nav",):
        if column in funds:
            funds[column] = funds[column].map(parse_number)
    funds["portfolio_group"] = [
        portfolio_group(name, code)
        for name, code in zip(funds["fund_name"], funds["fund_code"])
    ]
    funds = funds[funds["fund_code"].str.fullmatch(r"\d{6}", na=False)]
    funds = funds.drop_duplicates("fund_code", keep="first").reset_index(drop=True)
    return funds


# 检查日期和季度，去除重复持仓并生成质量统计。
def clean_holdings(frame: pd.DataFrame, settings: Settings) -> tuple[pd.DataFrame, dict]:
    holdings = frame.copy()
    input_rows = len(holdings)
    for column in ("fund_code", "stock_code"):
        if column not in holdings:
            holdings[column] = pd.Series(dtype="string")
        holdings[column] = holdings[column].map(normalize_code).astype("string")
    if "fund_report_date" not in holdings:
        holdings["fund_report_date"] = pd.Series(dtype="string")
    for column in ("fund_name", "stock_name", "holding_rank", "holding_pct",
                   "holding_shares_wan", "holding_value_wan", "current_price_cny",
                   "current_change_pct", "quote_fetched_at", "data_source"):
        if column not in holdings:
            holdings[column] = pd.NA
    # 用报告日期交叉验证报告年份和季度。
    parsed_dates = pd.to_datetime(holdings["fund_report_date"], errors="coerce")
    if "report_year" not in holdings:
        holdings["report_year"] = parsed_dates.dt.year
    else:
        from_date = pd.to_numeric(parsed_dates.dt.year, errors="coerce")
        holdings["report_year"] = pd.to_numeric(holdings["report_year"], errors="coerce").fillna(from_date)
    if "report_quarter" not in holdings:
        holdings["report_quarter"] = parsed_dates.dt.quarter
    else:
        from_date = pd.to_numeric(parsed_dates.dt.quarter, errors="coerce")
        holdings["report_quarter"] = pd.to_numeric(holdings["report_quarter"], errors="coerce").fillna(from_date)
    holdings["report_year"] = pd.to_numeric(holdings["report_year"], errors="coerce")
    holdings["report_quarter"] = pd.to_numeric(holdings["report_quarter"], errors="coerce")
    for column in ("holding_pct", "holding_shares_wan", "holding_value_wan", "current_price_cny",
                   "current_change_pct", "holding_rank"):
        if column in holdings:
            holdings[column] = holdings[column].map(parse_number)

    date_consistent = (
        parsed_dates.dt.year.eq(holdings["report_year"])
        & parsed_dates.dt.quarter.eq(holdings["report_quarter"])
    )
    report_date_mismatch_rows = int((parsed_dates.notna() & ~date_consistent).sum())
    in_scope = (
        holdings["report_year"].eq(settings.year)
        & holdings["report_quarter"].isin(settings.quarters)
        & parsed_dates.notna()
        & date_consistent
    )
    out_of_scope_rows = int((~in_scope).sum())
    holdings = holdings[in_scope].copy()
    holdings = holdings[
        holdings["fund_code"].str.fullmatch(r"\d{6}", na=False)
        & holdings["stock_code"].str.fullmatch(r"\d{6}", na=False)
        & parsed_dates.loc[holdings.index].notna()
    ].copy()
    holdings["fund_report_date"] = pd.to_datetime(
        holdings["fund_report_date"], errors="coerce"
    ).dt.strftime("%Y-%m-%d")
    holdings["report_year"] = holdings["report_year"].astype("int64")
    holdings["report_quarter"] = holdings["report_quarter"].astype("int64")
    # 同基金+报告日期+股票代码作为去重键。
    duplicate_mask = holdings.duplicated(
        ["fund_code", "fund_report_date", "stock_code"], keep=False
    )
    duplicate_rows = int(duplicate_mask.sum())
    rows_before_deduplication = len(holdings)
    if duplicate_rows:
        sort_cols = [column for column in ("holding_pct", "holding_value_wan") if column in holdings]
        if sort_cols:
            holdings = holdings.sort_values(sort_cols, ascending=False, na_position="last", kind="stable")
        holdings = holdings.drop_duplicates(
            ["fund_code", "fund_report_date", "stock_code"], keep="first"
        )
    duplicate_rows_removed = rows_before_deduplication - len(holdings)
    if "fund_name" not in holdings:
        holdings["fund_name"] = pd.NA
    holdings["portfolio_group"] = [
        portfolio_group(name, code)
        for name, code in zip(holdings["fund_name"], holdings["fund_code"])
    ]
    holdings = holdings.sort_values(
        ["report_year", "report_quarter", "fund_code", "holding_rank"],
        na_position="last", kind="stable",
    ).reset_index(drop=True)
    # 将数据质量结果写入可检查的指标表。
    quality = {
        "input_rows": input_rows,
        "clean_rows": len(holdings),
        "out_of_scope_rows": out_of_scope_rows,
        "report_date_mismatch_rows": report_date_mismatch_rows,
        "duplicate_key_rows_detected": duplicate_rows,
        "duplicate_rows_removed": duplicate_rows_removed,
        "missing_holding_pct": int(holdings.get("holding_pct", pd.Series(dtype=float)).isna().sum()),
        "missing_shares": int(holdings.get("holding_shares_wan", pd.Series(dtype=float)).isna().sum()),
        "missing_holding_value": int(holdings.get("holding_value_wan", pd.Series(dtype=float)).isna().sum()),
        "selected_quarters": ",".join(str(q) for q in settings.quarters),
        "missing_values_filled_with_zero": 0,
    }
    return holdings, quality


# 输出输入行数、重复、缺失等质量指标。
def build_quality_report(
    funds: pd.DataFrame, holdings: pd.DataFrame, quality: dict
) -> pd.DataFrame:
    records = [
        {"check": name, "value": value}
        for name, value in quality.items()
    ]
    records.extend([
        {"check": "fund_rows", "value": len(funds)},
        {"check": "unique_fund_codes", "value": funds["fund_code"].nunique() if "fund_code" in funds else 0},
        {"check": "holding_key_duplicates_after_cleaning", "value": int(holdings.duplicated(
            ["fund_code", "fund_report_date", "stock_code"]
        ).sum()) if not holdings.empty else 0},
        {"check": "holding_fund_codes_missing", "value": int(holdings["fund_code"].isna().sum()) if "fund_code" in holdings else 0},
        {"check": "holding_stock_codes_missing", "value": int(holdings["stock_code"].isna().sum()) if "stock_code" in holdings else 0},
    ])
    return pd.DataFrame(records)
