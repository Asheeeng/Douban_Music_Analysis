"""Portfolio-level metrics with an explicit A/C share-class counting rule."""
# FundScope 教学注释：按函数职责阅读；本次保留全部已有业务语句。
from __future__ import annotations

import pandas as pd


SHARE_CLASS_RULE = (
    "A/C suffixes at the end of the fund name are grouped as one portfolio. "
    "For duplicate portfolio-quarter-stock holdings, the largest reported value is kept; "
    "other names remain separate fund-code observations."
)


# 同组同季度同股票保留一条，避免 A/C 重复统计。
def _unique_portfolio_holdings(holdings: pd.DataFrame) -> pd.DataFrame:
    if holdings.empty:
        return holdings.copy()
    frame = holdings.copy()
    sort_cols = [column for column in ("holding_value_wan", "holding_pct") if column in frame]
    if sort_cols:
        frame = frame.sort_values(sort_cols, ascending=False, na_position="last", kind="stable")
    keys = ["portfolio_group", "report_year", "report_quarter", "stock_code"]
    return frame.drop_duplicates(keys, keep="first").copy()


# 每个投资组合选择一条代表记录。
def _portfolio_fund_rows(funds: pd.DataFrame, *, prefer: str = "size") -> pd.DataFrame:
    if funds.empty:
        return funds.copy()
    frame = funds.copy()
    if "portfolio_group" not in frame:
        frame["portfolio_group"] = frame.get("fund_code", pd.Series(index=frame.index, dtype="string")).astype(str)
    if "near_1y_return_pct" not in frame:
        frame["near_1y_return_pct"] = float("nan")
    if "fund_size_yi" not in frame:
        frame["fund_size_yi"] = float("nan")
    first, second = (("near_1y_return_pct", "fund_size_yi") if prefer == "return"
                     else ("fund_size_yi", "near_1y_return_pct"))
    frame = frame.sort_values(
        [first, second], ascending=False,
        na_position="last", kind="stable",
    )
    return frame.drop_duplicates("portfolio_group", keep="first").copy()


# 计算收益排行、热门股票、市值及季度对比等指标。
def analyze(funds: pd.DataFrame, holdings: pd.DataFrame, top_n: int = 20) -> dict[str, pd.DataFrame | dict]:
    """Return all requested analysis tables without mixing reporting quarters."""
    portfolio_funds = _portfolio_fund_rows(funds, prefer="size")
    return_funds = _portfolio_fund_rows(funds, prefer="return")
    if "near_1y_return_pct" in return_funds:
        top_funds = return_funds.sort_values(
            "near_1y_return_pct", ascending=False, na_position="last", kind="stable"
        ).head(top_n).reset_index(drop=True)
    else:
        top_funds = return_funds.head(top_n).reset_index(drop=True)

    if holdings.empty:
        empty = pd.DataFrame()
        return {
            "top_funds": top_funds, "hot_stocks": empty, "stock_values": empty,
            "quarter_comparison": empty, "fund_size_return": portfolio_funds,
            "meta": {"portfolio_rule": SHARE_CLASS_RULE, "comparison_portfolios": 0,
                     "latest_quarter": None},
        }

    positions = holdings.copy()
    if "portfolio_group" not in positions:
        fund_groups = funds.set_index("fund_code")["portfolio_group"].to_dict()
        positions["portfolio_group"] = positions["fund_code"].map(fund_groups).fillna(
            "code:" + positions["fund_code"].astype(str)
        )
    positions = _unique_portfolio_holdings(positions)

    # 热门股票按去重后的投资组合数统计。
    popular = positions.groupby("stock_code", dropna=False).agg(
        stock_name=("stock_name", "first"),
        portfolio_count=("portfolio_group", "nunique"),
        observed_portfolio_quarters=("portfolio_group", "size"),
    ).reset_index().sort_values(
        ["portfolio_count", "stock_code"], ascending=[False, True], kind="stable"
    ).head(10).reset_index(drop=True)

    # 持仓市值按报告期分别求和，不能跨季度混算。
    stock_values = positions.groupby(
        ["report_year", "report_quarter", "stock_code"], dropna=False
    ).agg(
        stock_name=("stock_name", "first"),
        portfolio_count=("portfolio_group", "nunique"),
        holding_value_wan=("holding_value_wan", lambda values: values.sum(min_count=1)),
        holding_shares_wan=("holding_shares_wan", lambda values: values.sum(min_count=1)),
    ).reset_index()
    stock_values["quarter_label"] = (
        stock_values["report_year"].astype(str) + "Q" + stock_values["report_quarter"].astype(str)
    )

    available_quarters = sorted(
        {(int(y), int(q)) for y, q in zip(positions["report_year"], positions["report_quarter"])}
    )
    comparison = pd.DataFrame()
    common_portfolio_count = 0
    # 季度对比只针对共同观察到的投资组合。
    if len(available_quarters) >= 2:
        q1 = min(q for _, q in available_quarters)
        q2 = max(q for _, q in available_quarters)
        year = max(y for y, _ in available_quarters)
        left = positions[(positions["report_year"] == year) & (positions["report_quarter"] == q1)]
        right = positions[(positions["report_year"] == year) & (positions["report_quarter"] == q2)]
        common = set(left["portfolio_group"].dropna()) & set(right["portfolio_group"].dropna())
        common_portfolio_count = len(common)
        if common:
            left = left[left["portfolio_group"].isin(common)]
            right = right[right["portfolio_group"].isin(common)]
            # 按股票汇总某个季度的组合数和市值。
            def aggregate_quarter(frame: pd.DataFrame, prefix: str) -> pd.DataFrame:
                result = frame.groupby("stock_code").agg(
                    stock_name=("stock_name", "first"),
                    portfolio_count=("portfolio_group", "nunique"),
                    holding_value_wan=("holding_value_wan", lambda values: values.sum(min_count=1)),
                ).reset_index()
                return result.rename(columns={
                    "portfolio_count": f"{prefix}_top10_portfolios",
                    "holding_value_wan": f"{prefix}_value_wan",
                    "stock_name": "stock_name",
                })
            comparison = aggregate_quarter(left, f"q{q1}").merge(
                aggregate_quarter(right, f"q{q2}"), on="stock_code", how="outer", suffixes=("_q1", "_q2")
            )
            name_cols = [column for column in comparison.columns if column.startswith("stock_name")]
            if name_cols:
                comparison["stock_name"] = comparison[name_cols].bfill(axis=1).iloc[:, 0]
                comparison = comparison.drop(columns=[column for column in name_cols if column != "stock_name"])
            for column in (f"q{q1}_top10_portfolios", f"q{q2}_top10_portfolios"):
                comparison[column] = comparison[column].fillna(0).astype(int)
            comparison["portfolio_count_change"] = (
                comparison[f"q{q2}_top10_portfolios"] - comparison[f"q{q1}_top10_portfolios"]
            )
            comparison["value_change_wan"] = (
                comparison[f"q{q2}_value_wan"] - comparison[f"q{q1}_value_wan"]
            )
            comparison = comparison.sort_values(
                [f"q{q2}_top10_portfolios", f"q{q1}_top10_portfolios", "stock_code"],
                ascending=[False, False, True], kind="stable",
            ).reset_index(drop=True)

    valid_quarters = stock_values[["report_year", "report_quarter"]].drop_duplicates()
    latest_quarter = tuple(valid_quarters.sort_values(
        ["report_year", "report_quarter"]
    ).iloc[-1].tolist()) if not valid_quarters.empty else None
    size_return_cols = [column for column in (
        "portfolio_group", "fund_code", "fund_name", "fund_size_yi",
        "fund_size_as_of_date", "source_date", "near_1y_return_pct",
    ) if column in portfolio_funds]
    # 规模和近一年收益率必须使用可比截止日期。
    size_candidates = portfolio_funds[size_return_cols].copy()
    required = [column for column in (
        "fund_size_yi", "fund_size_as_of_date", "source_date", "near_1y_return_pct",
    ) if column in size_candidates]
    size_candidates = size_candidates.dropna(subset=required)
    if {"fund_size_as_of_date", "source_date"}.issubset(size_candidates.columns):
        size_return = size_candidates[
            size_candidates["fund_size_as_of_date"].astype(str).str[:10]
            == size_candidates["source_date"].astype(str).str[:10]
        ].reset_index(drop=True)
    else:
        size_return = size_candidates.iloc[0:0].copy()
    excluded_time_mismatch = len(size_candidates) - len(size_return)

    return {
        "top_funds": top_funds,
        "hot_stocks": popular,
        "stock_values": stock_values,
        "quarter_comparison": comparison,
        "fund_size_return": size_return,
        "meta": {
            "portfolio_rule": SHARE_CLASS_RULE,
            "comparison_portfolios": common_portfolio_count,
            "latest_quarter": latest_quarter,
            "stock_popularity_scope": "unique portfolio groups across selected quarterly top-ten holdings",
            "stock_value_scope": "reported top-ten market values, summed within report quarter",
            "size_return_scope": "only fund-size and one-year-return observations with matching as-of dates",
            "size_return_time_mismatch_excluded": excluded_time_mismatch,
        },
    }
