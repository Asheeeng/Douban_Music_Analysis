"""Eastmoney and AKShare collection routines with bounded retries."""
# FundScope 教学注释：按函数职责阅读；本次保留全部已有业务语句。
from __future__ import annotations

import json
import random
import re
import time
from dataclasses import dataclass
from datetime import datetime
from typing import Callable, TypeVar

import akshare as ak
import pandas as pd
import requests
from bs4 import BeautifulSoup

from config import QUARTER_END, Settings

R = TypeVar("R")
RANK_URL = "https://fundapi.eastmoney.com/fundtradenew.aspx"
DETAIL_URL = "https://fundf10.eastmoney.com/ccmx_{code}.html"
MOBILE_POS_URL = "https://fundmobapi.eastmoney.com/FundMNewApi/FundMNInverstPosition"
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/123.0.0.0 Safari/537.36"
    ),
    "Referer": "https://fund.eastmoney.com/",
}
FUND_COLUMNS = [
    "fund_code", "fund_name", "source_date", "nav", "daily_change_pct",
    "near_1w_pct", "near_1m_pct", "near_3m_pct", "near_6m_pct",
    "near_1y_return_pct", "near_2y_pct", "near_3y_pct", "year_to_date_pct",
    "since_inception_pct", "minimum_purchase", "original_fee", "current_fee",
    "inception_date", "manager", "fund_type_name", "management_company",
    "fund_size_text",
]
HOLDING_COLUMNS = [
    "fund_code", "fund_name", "fund_report_date", "report_year", "report_quarter",
    "holding_rank", "stock_code", "stock_name", "holding_pct",
    "holding_shares_wan", "holding_value_wan", "current_price_cny",
    "current_change_pct", "quote_fetched_at", "data_source",
]
FAILURE_COLUMNS = ["fund_code", "stage", "reason", "retry_count"]


class RetryError(RuntimeError):
    """An operation failed after a bounded number of attempts."""

    # 记录请求失败原因及尝试次数。
    def __init__(self, message: str, attempts: int):
        super().__init__(message)
        self.attempts = attempts


# 统一基金/股票代码为六位字符串，保护前导零。
def normalize_code(value: object) -> str:
    """Normalize fund/stock codes as six-character strings without losing zeros."""
    if value is None or pd.isna(value):
        return ""
    code = str(value).strip()
    if code[:1].lower() in {"d", "f"}:
        code = code[1:]
    if re.fullmatch(r"\d+\.0+", code):
        code = code.split(".", 1)[0]
    return code.zfill(6) if code.isdigit() and len(code) <= 6 else ""


# 包装第三方接口，失败时有限重试。
def retry_call(
    operation: Callable[[], R], *, retries: int = 3, delay_seconds: float = 0.0,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> R:
    """Call operation up to retries times; expose the actual attempt count on failure."""
    last_error: Exception | None = None
    for attempt in range(1, retries + 1):
        try:
            return operation()
        except Exception as exc:  # network/API errors vary by source library
            last_error = exc
            if attempt < retries and delay_seconds > 0:
                sleep_fn(delay_seconds * attempt)
    assert last_error is not None
    raise RetryError(f"failed after {retries} attempts: {last_error}", retries) from last_error


# 请求 HTTP 页面；短暂网络故障才重试。
def _get(url: str, settings: Settings, *, params: dict | None = None) -> requests.Response:
    last_error: Exception | None = None
    for attempt in range(1, settings.max_retries + 1):
        try:
            response = requests.get(
                url, params=params, headers=HEADERS, timeout=settings.request_timeout
            )
            response.raise_for_status()
            return response
        except requests.HTTPError as exc:
            last_error = exc
            status = exc.response.status_code if exc.response is not None else None
            if status is not None and 400 <= status < 500 and status != 429:
                raise RetryError(f"HTTP {status}: {exc}", attempt) from exc
        except requests.RequestException as exc:
            last_error = exc
        if attempt < settings.max_retries:
            time.sleep(attempt + random.uniform(0.1, 0.5))
    assert last_error is not None
    raise RetryError(str(last_error), settings.max_retries) from last_error


# 把字符串百分比等值转为数字，缺失记 NaN。
def _number(value: object) -> float:
    if value is None or pd.isna(value):
        return float("nan")
    text = str(value).strip().replace(",", "").replace("%", "")
    if not text or text in {"-", "--", "—", "暂无", "None", "nan"}:
        return float("nan")
    try:
        return float(text)
    except ValueError:
        return float("nan")


# 请求收益排行榜并按近一年收益率排序。
def fetch_fund_ranking(settings: Settings) -> pd.DataFrame:
    """Fetch the Eastmoney fund ranking, already ordered by trailing one-year return."""
    records: dict[str, dict] = {}
    # 包含最后一页，避免分页边界遗漏。
    for page in range(1, settings.page_count + 1):
        response = _get(
            RANK_URL, settings,
            params={"ft": settings.fund_type, "sc": "1n", "st": "desc", "pi": page,
                    "pn": 100, "fl": 0, "isab": 1},
        )
        response.encoding = "utf-8"
        match = re.search(r"\bdatas\s*:\s*(\[)", response.text)
        if not match:
            raise ValueError("排行榜响应中未找到 datas 数组")
        items, _ = json.JSONDecoder().raw_decode(response.text, match.start(1))
        # 按上游接口的竖线字段格式解析排行榜。
        for item in items:
            parts = str(item).split("|")
            if len(parts) <= 16:
                continue
            code = normalize_code(parts[0])
            if not code:
                continue
            records[code] = {
                "fund_code": code, "fund_name": parts[1], "source_date": parts[3],
                "nav": parts[4], "daily_change_pct": parts[5],
                "near_1w_pct": parts[6], "near_1m_pct": parts[7],
                "near_3m_pct": parts[8], "near_6m_pct": parts[9],
                "near_1y_return_pct": parts[10], "near_2y_pct": parts[11],
                "near_3y_pct": parts[12], "year_to_date_pct": parts[13],
                "since_inception_pct": parts[14], "minimum_purchase": parts[-5],
                "original_fee": parts[-4], "current_fee": parts[-3],
                "inception_date": pd.NA, "manager": pd.NA, "fund_type_name": pd.NA,
                "management_company": pd.NA, "fund_size_text": pd.NA,
            }
        if page < settings.page_count:
            time.sleep(random.uniform(*settings.request_gap_seconds))
    frame = pd.DataFrame(records.values(), columns=FUND_COLUMNS)
    if frame.empty:
        raise ValueError("排行榜没有解析出有效基金")
    frame["_return"] = frame["near_1y_return_pct"].map(_number)
    frame = frame.sort_values("_return", ascending=False, na_position="last", kind="stable")
    return frame.drop(columns="_return").reset_index(drop=True)


# 用 BeautifulSoup 从 HTML 中取基金基本资料。
def fetch_fund_detail(code: str, settings: Settings) -> dict:
    response = _get(DETAIL_URL.format(code=code), settings)
    soup = BeautifulSoup(response.text, "html.parser")
    # 定位基金资料网页的指定 div。
    block = soup.find("div", class_="bs_gl")
    labels = block.find_all("label") if block else []
    if len(labels) < 5:
        raise ValueError("基金详情页缺少 bs_gl 或字段")

    # 读取某个 HTML 标签中的文本并清除多余空白。
    def field(index: int, tag_name: str) -> str | None:
        tag = labels[index].find(tag_name)
        return re.sub(r"\s+", " ", tag.get_text(" ", strip=True)) if tag else None

    return {
        "inception_date": field(0, "span"), "manager": field(1, "a"),
        "fund_type_name": field(2, "span"), "management_company": field(3, "a"),
        "fund_size_text": field(4, "span"),
    }


# 用 AKShare 获取持仓，再按选定季度取前十。
def fetch_akshare_positions(code: str, fund_name: str, settings: Settings) -> list[dict]:
    """Fetch only selected report quarters, retaining reported counts/value and source date."""
    # AKShare 已封装持仓网络请求和响应解析。
    frame = ak.fund_portfolio_hold_em(symbol=code, date=str(settings.year))
    if frame is None or frame.empty:
        raise ValueError("AKShare 返回空持仓表")
    required = {"股票代码", "股票名称", "占净值比例", "持股数", "持仓市值", "季度"}
    missing = required - set(frame.columns)
    if missing:
        raise ValueError(f"AKShare 持仓缺少字段：{sorted(missing)}")

    rows: list[dict] = []
    quarter_text = frame["季度"].astype("string")
    for quarter in settings.quarters:
        label = f"{settings.year}年{quarter}季度"
        # 先筛选季度，避免 Q1 和 Q2 混在一起。
        selected = frame[quarter_text.str.startswith(label, na=False)].copy()
        if selected.empty:
            continue
        selected["_ratio"] = selected["占净值比例"].map(_number)
        selected = selected.sort_values("_ratio", ascending=False, na_position="last", kind="stable")
        report_date = f"{settings.year}-{QUARTER_END[quarter]}"
        for rank, source in enumerate(selected.head(10).to_dict("records"), 1):
            stock_code = normalize_code(source.get("股票代码"))
            if not stock_code:
                continue
            rows.append({
                "fund_code": code, "fund_name": fund_name,
                "fund_report_date": report_date, "report_year": settings.year,
                "report_quarter": quarter, "holding_rank": rank,
                "stock_code": stock_code, "stock_name": str(source.get("股票名称") or "").strip() or pd.NA,
                "holding_pct": source.get("占净值比例"),
                "holding_shares_wan": source.get("持股数"),
                "holding_value_wan": source.get("持仓市值"),
                "current_price_cny": pd.NA, "current_change_pct": pd.NA,
                "quote_fetched_at": pd.NA, "data_source": "AKShare/Eastmoney",
            })
    return rows


# AKShare 出错时使用移动端备用接口；缺字段仍留空。
def fetch_mobile_positions_fallback(code: str, fund_name: str, settings: Settings) -> list[dict]:
    """Legacy Eastmoney mobile fallback; returned fields are not filled when absent."""
    response = _get(
        MOBILE_POS_URL, settings,
        params={"FCODE": code, "deviceid": "fundscope-python", "plat": "Android",
                "product": "EFund", "version": "6.2.8"},
    )
    # 备用接口返回 JSON，缺少的股数/市值不填假数据。
    payload = response.json()
    data = payload.get("Datas") or {}
    holdings = data.get("fundStocks") or []
    report_date = str(payload.get("Expansion") or "").strip()
    allowed = {f"{settings.year}-{QUARTER_END[q]}" for q in settings.quarters}
    if report_date not in allowed or not holdings:
        raise ValueError(f"备用接口报告期 {report_date!r} 不在所选季度内或无持仓")
    year, month, _ = map(int, report_date.split("-"))
    quarter = (month - 1) // 3 + 1
    result = []
    for item in holdings[:10]:
        stock_code = normalize_code(item.get("GPDM"))
        if not stock_code:
            continue
        result.append({
            "fund_code": code, "fund_name": fund_name, "fund_report_date": report_date,
            "report_year": year, "report_quarter": quarter, "holding_rank": len(result) + 1,
            "stock_code": stock_code, "stock_name": item.get("GPJC") or pd.NA,
            "holding_pct": item.get("JZBL"), "holding_shares_wan": pd.NA,
            "holding_value_wan": pd.NA, "current_price_cny": pd.NA,
            "current_change_pct": pd.NA, "quote_fetched_at": pd.NA,
            "data_source": "Eastmoney mobile (partial fields)",
        })
    return result


# 给持仓补充当前股票行情和实际抓取时间。
def fetch_current_quotes(holdings: list[dict], settings: Settings) -> tuple[list[dict], list[dict]]:
    """Attach current quotes explicitly timestamped as current, never as report-date prices."""
    if not holdings or not settings.fetch_live_quotes:
        return holdings, []
    try:
        quote_frame = retry_call(
            lambda: ak.stock_zh_a_spot_em(), retries=settings.max_retries, delay_seconds=1.0
        )
        required = {"代码", "最新价", "涨跌幅"}
        if quote_frame is None or quote_frame.empty or not required.issubset(quote_frame.columns):
            raise ValueError("实时行情为空或缺少代码/最新价/涨跌幅字段")
    except Exception as exc:
        attempts = getattr(exc, "attempts", 1)
        codes = sorted({row["fund_code"] for row in holdings})
        failures = [{"fund_code": code, "stage": "live_quotes", "reason": str(exc),
                     "retry_count": attempts} for code in codes]
        return holdings, failures

    quote_frame = quote_frame.copy()
    quote_frame["_code"] = quote_frame["代码"].map(normalize_code)
    # 按股票代码建索引，一次行情请求可匹配多条持仓。
    lookup = quote_frame.drop_duplicates("_code").set_index("_code").to_dict("index")
    timestamp = datetime.now().astimezone().isoformat(timespec="seconds")
    for row in holdings:
        quote = lookup.get(row["stock_code"])
        if not quote:
            continue
        price = pd.to_numeric(quote.get("最新价"), errors="coerce")
        change = pd.to_numeric(quote.get("涨跌幅"), errors="coerce")
        if pd.notna(price):
            row["current_price_cny"] = float(price)
        if pd.notna(change):
            row["current_change_pct"] = float(change)
        if pd.notna(price) or pd.notna(change):
            row["quote_fetched_at"] = timestamp
    return holdings, []


# 批量采集所选基金，收集详情、持仓及失败信息。
def collect_data(settings: Settings) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Run the real collection stages and return fund, holdings, and failure tables."""
    full_ranking = fetch_fund_ranking(settings)
    ranking = full_ranking.head(settings.top_n).copy()
    funds: list[dict] = []
    holdings: list[dict] = []
    failures: list[dict] = []
    for index, fund in enumerate(ranking.to_dict("records"), 1):
        code, name = fund["fund_code"], fund["fund_name"]
        print(f"[{index}/{len(ranking)}] {name} ({code})")
        detail = {key: pd.NA for key in
                  ("inception_date", "manager", "fund_type_name", "management_company", "fund_size_text")}
        try:
            detail = retry_call(
                lambda: fetch_fund_detail(code, settings), retries=settings.max_retries,
                delay_seconds=0.5,
            )
        except Exception as exc:
            failures.append({"fund_code": code, "stage": "fund_detail", "reason": str(exc),
                             "retry_count": getattr(exc, "attempts", 1)})
        funds.append({**fund, **detail})

        try:
            position_rows = retry_call(
                lambda: fetch_akshare_positions(code, name, settings),
                retries=settings.max_retries, delay_seconds=1.0,
            )
            if not position_rows:
                raise ValueError(f"AKShare 未找到 {settings.year} 年所选季度 {settings.quarters} 的持仓")
            holdings.extend(position_rows)
            found_quarters = {row["report_quarter"] for row in position_rows}
            for quarter in settings.quarters:
                if quarter not in found_quarters:
                    failures.append({
                        "fund_code": code, "stage": f"holdings_{settings.year}_q{quarter}",
                        "reason": "AKShare 未返回该季度持仓；该季度记录保持缺失。",
                        "retry_count": 1,
                    })
        except Exception as ak_error:
            try:
                position_rows = fetch_mobile_positions_fallback(code, name, settings)
                if not position_rows:
                    raise ValueError("备用接口没有有效持仓")
                holdings.extend(position_rows)
            except Exception as fallback_error:
                failures.append({
                    "fund_code": code, "stage": "holdings",
                    "reason": f"AKShare: {ak_error}; mobile fallback: {fallback_error}",
                    "retry_count": getattr(ak_error, "attempts", 1)
                                   + getattr(fallback_error, "attempts", 1),
                })
        if index < len(ranking):
            time.sleep(random.uniform(*settings.request_gap_seconds))

    # 运行时行情单独计时，不能冒充报告期历史价格。
    holdings, quote_failures = fetch_current_quotes(holdings, settings)
    failures.extend(quote_failures)
    fund_frame = pd.DataFrame(funds, columns=FUND_COLUMNS)
    holding_frame = pd.DataFrame(holdings, columns=HOLDING_COLUMNS)
    failure_frame = pd.DataFrame(failures, columns=FAILURE_COLUMNS)
    return full_ranking, fund_frame, holding_frame, failure_frame
