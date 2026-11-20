"""FundScope V1.1 pipeline entry point: collect, clean, analyze and visualize."""
# FundScope 教学注释：按函数职责阅读；本次保留全部已有业务语句。
from __future__ import annotations

import importlib.metadata
import json
import logging
import platform
import shutil
import sys
from datetime import datetime
from pathlib import Path

import pandas as pd

from config import CONFIG, ROOT_DIR, Settings
from src.analyzer import analyze
from src.cleaner import build_quality_report, clean_funds, clean_holdings
from src.crawler import collect_data
from src.quarterly import (merge_stock_quarters, merge_fund_quarters,
                           collect_return_history, calculate_quarter_returns)
from src.visualizer import generate_all, generate_quarter_extensions


# 把 Path 等对象转换为 JSON 可保存的类型。
def _json_default(value):
    if isinstance(value, Path):
        return str(value)
    if hasattr(value, "item"):
        return value.item()
    return str(value)


# 统一保存配置和运行状态 JSON。
def _write_json(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, default=_json_default), encoding="utf-8")


# 导出带 BOM 的 UTF-8 CSV，方便 Excel 显示中文。
def _save_csv(path: Path, frame: pd.DataFrame) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    frame.to_csv(path, index=False, encoding="utf-8-sig")


# 归档当前运行文件，保留历史实验痕迹。
def _archive_copy(source: Path, base: Path, run_id: str) -> None:
    destination = base / run_id / source.name
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, destination)


# 校验季度、页数和重试参数。
def _validate(settings: Settings) -> None:
    if not settings.quarters or any(q not in (1, 2, 3, 4) for q in settings.quarters):
        raise ValueError("quarters 必须是 1 到 4 之间的季度序号")
    if len(set(settings.quarters)) != len(settings.quarters):
        raise ValueError("quarters 不应包含重复值")
    if settings.page_count < 1 or settings.top_n < 1 or settings.max_retries < 1:
        raise ValueError("page_count、top_n、max_retries 必须大于 0")


# 记录 Python 与各依赖库的版本。
def _runtime_versions() -> dict:
    packages = ("akshare", "beautifulsoup4", "requests", "pandas", "pyecharts", "matplotlib")
    versions = {}
    for package in packages:
        try:
            versions[package] = importlib.metadata.version(package)
        except importlib.metadata.PackageNotFoundError:
            versions[package] = "not-installed"
    return {"python": platform.python_version(), "dependencies": versions}


# 整个程序的主流水线：采集→清洗→统计→绘图→归档。
def run(settings: Settings = CONFIG) -> Path:
    """Run one immutable collection and analysis snapshot and return its run directory."""
    _validate(settings)
    started = datetime.now().astimezone()
    run_id = started.strftime("%Y%m%d-%H%M%S-%f")
    run_dir = ROOT_DIR / "runs" / run_id
    # 每次运行创建独立时间戳目录，防止结果互相覆盖。
    folders = {
        "raw": run_dir / "raw", "cleaned": run_dir / "cleaned",
        "analysis": run_dir / "analysis", "html": run_dir / "output" / "html",
        "png": run_dir / "output" / "png", "logs": run_dir / "logs",
    }
    for folder in folders.values():
        folder.mkdir(parents=True, exist_ok=True)
    log_path = folders["logs"] / "run.log"
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        handlers=[logging.FileHandler(log_path, encoding="utf-8"), logging.StreamHandler(sys.stdout)],
        force=True,
    )
    logger = logging.getLogger("fundscope")
    started_text = started.isoformat(timespec="seconds")
    config_payload = settings.as_json()
    config_payload.update({"run_id": run_id, "started_at": started_text})
    _write_json(run_dir / "config.json", config_payload)
    _write_json(run_dir / "runtime.json", _runtime_versions())
    _write_json(run_dir / "run_status.json", {"status": "running", "started_at": started_text})

    try:
        logger.info("FundScope V1.1 run %s; year=%s quarters=%s page_count=%s top_n=%s",
                    run_id, settings.year, settings.quarters, settings.page_count, settings.top_n)
        # 第一阶段：采集原始数据并保存错误记录。
        ranking, raw_funds, raw_holdings, failures = collect_data(settings)
        _save_csv(folders["raw"] / "fund_ranking_all_pages.csv", ranking)
        _save_csv(folders["raw"] / "fund_details_selected.csv", raw_funds)
        _save_csv(folders["raw"] / "holdings_top10_by_quarter.csv", raw_holdings)
        _save_csv(folders["raw"] / "collection_failures.csv", failures)
        logger.info("Collection: ranking=%s selected_funds=%s holding_rows=%s failures=%s",
                    len(ranking), len(raw_funds), len(raw_holdings), len(failures))

        # 第二阶段：清洗与质量验证。
        funds = clean_funds(raw_funds)
        holdings, quality = clean_holdings(raw_holdings, settings)
        quality_frame = build_quality_report(funds, holdings, quality)
        _save_csv(folders["cleaned"] / "funds_cleaned.csv", funds)
        _save_csv(folders["cleaned"] / "holdings_cleaned.csv", holdings)
        _save_csv(folders["cleaned"] / "data_quality.csv", quality_frame)

        # 第三阶段：计算课程作业需要的分析指标。
        analyses = analyze(funds, holdings, top_n=20)
        csv_names = {
            "top_funds": "top_funds_by_return.csv",
            "hot_stocks": "popular_stocks.csv",
            "stock_values": "stock_holding_value_by_quarter.csv",
            "quarter_comparison": "quarter_comparison.csv",
            "fund_size_return": "fund_size_vs_return.csv",
        }
        for key, filename in csv_names.items():
            _save_csv(folders["analysis"] / filename, analyses[key])
        # 最新作业：对齐两季度各股票及各投资组合的前十大持仓总市值。
        stock_compare = merge_stock_quarters(analyses["stock_values"], settings.year, settings.quarters)
        fund_values = merge_fund_quarters(holdings, settings.year, settings.quarters)

        # 获取该基金份额真正的历史收益序列，而非把今天的近一年收益率当成季度收益。
        if len(settings.quarters) == 2:
            return_history, return_failures = collect_return_history(funds, settings)
            quarter_returns = calculate_quarter_returns(
                funds, return_history, settings.year, settings.quarters)
        else:
            return_history = pd.DataFrame()
            return_failures = pd.DataFrame(columns=["fund_code", "stage", "reason", "retry_count"])
            quarter_returns = pd.DataFrame()
        _save_csv(folders["raw"] / "fund_return_history.csv", return_history)
        _save_csv(folders["raw"] / "historical_return_failures.csv", return_failures)
        _save_csv(folders["analysis"] / "cross_quarter_stock_values.csv", stock_compare)
        _save_csv(folders["analysis"] / "cross_quarter_fund_values.csv", fund_values)
        _save_csv(folders["analysis"] / "fund_quarter_returns.csv", quarter_returns)
        if not return_failures.empty:
            logger.warning("历史收益接口失败 %s 只份额，失败详情见历史收益失败 CSV",
                           len(return_failures))

        analysis_meta = analyses["meta"]
        analysis_meta.update({
            "year": settings.year,
            "quarters": list(settings.quarters),
            "fund_codes_collected": int(raw_funds["fund_code"].nunique()) if "fund_code" in raw_funds else 0,
            "holding_rows_collected": len(raw_holdings),
            "holding_rows_cleaned": len(holdings),
            "units": {"holding_shares_wan": "万股", "holding_value_wan": "万元",
                      "fund_size_yi": "亿元", "current_price_cny": "元"},
            "timing_note": "current_price_cny/current_change_pct are current quotes stamped quote_fetched_at; they are not quarter-end prices.",
            "holding_scope_note": "AKShare positions are truncated to the disclosed top ten for each selected quarter; absence from top ten is not proof of zero portfolio exposure.",
        })
        _write_json(folders["analysis"] / "analysis_metadata.json", analysis_meta)
        scope = f"{settings.year} 年所选季度 {', '.join('Q' + str(q) for q in settings.quarters)}"
        # 第四阶段：输出交互图和报告图片。
        generated = generate_all(analyses, folders["html"], folders["png"], scope=scope)

        if len(settings.quarters) == 2:
            generated.extend(generate_quarter_extensions(
                stock_compare, fund_values, quarter_returns,
                folders["html"], folders["png"], scope=scope,
                quarters=settings.quarters,
            ))

        for subdir in ("raw", "cleaned", "analysis"):
            for path in folders[subdir].iterdir():
                _archive_copy(path, settings.data_dir / subdir, run_id)
        for key in ("html", "png"):
            for path in folders[key].iterdir():
                _archive_copy(path, settings.output_dir / key, run_id)
        _archive_copy(log_path, ROOT_DIR / "logs", run_id)

        finished = datetime.now().astimezone()
        status = {
            "status": "complete", "started_at": started_text,
            "finished_at": finished.isoformat(timespec="seconds"),
            "funds_in_ranking": int(ranking["fund_code"].nunique()) if "fund_code" in ranking else 0,
            "funds_selected": int(raw_funds["fund_code"].nunique()) if "fund_code" in raw_funds else 0,
            "funds_with_details": int(raw_funds["inception_date"].notna().sum())
                                  if "inception_date" in raw_funds else 0,
            "funds_with_holdings": int(holdings["fund_code"].nunique()) if "fund_code" in holdings else 0,
            "unique_portfolio_groups": int(holdings["portfolio_group"].nunique())
                                       if "portfolio_group" in holdings else 0,
            "holding_rows_q1": int((holdings["report_quarter"] == 1).sum()) if "report_quarter" in holdings else 0,
            "holding_rows_q2": int((holdings["report_quarter"] == 2).sum()) if "report_quarter" in holdings else 0,
            "failed_stages": len(failures),
            "historical_return_failure_funds": len(return_failures),
            "historical_return_observations": len(return_history),
            "quarterly_return_rows": len(quarter_returns),
            "html_charts": sum(path.suffix == ".html" for pair in generated for path in pair),
            "png_charts": sum(path.suffix == ".png" for pair in generated for path in pair),
            "time_aligned_scale_return_points": len(analyses["fund_size_return"]),
            "scale_return_time_mismatch_excluded": int(analyses["meta"].get("size_return_time_mismatch_excluded", 0)),
        }
        _write_json(run_dir / "run_status.json", status)
        logger.info("Complete: %s", status)
        print(f"运行结果：{run_dir}")
        return run_dir
    # 任何阶段失败都记录为 failed，防止误报成功。
    except Exception as exc:
        logger.exception("Run failed: %s", exc)
        _write_json(run_dir / "run_status.json", {
            "status": "failed", "started_at": started_text,
            "failed_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "error": str(exc),
        })
        _archive_copy(log_path, ROOT_DIR / "logs", run_id)
        raise


# 唯一启动入口，运行 python main.py 即可。
def main() -> None:
    run(CONFIG)


if __name__ == "__main__":
    main()
