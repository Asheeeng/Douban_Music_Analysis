"""Pyecharts HTML and Matplotlib PNG charts from analyzed CSV-backed tables."""
# FundScope 教学注释：按函数职责阅读；本次保留全部已有业务语句。
from __future__ import annotations

import math
import os
from pathlib import Path
from tempfile import gettempdir

_CACHE_ROOT = Path(gettempdir()) / "fundscope-cache"
_CACHE_ROOT.mkdir(parents=True, exist_ok=True)
os.environ.setdefault("MPLCONFIGDIR", str(_CACHE_ROOT / "matplotlib"))
os.environ.setdefault("XDG_CACHE_HOME", str(_CACHE_ROOT / "xdg"))

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager
from matplotlib.font_manager import FontProperties
import pandas as pd
from pyecharts import options as opts
from pyecharts.charts import Bar, Scatter, WordCloud
from pyecharts.globals import SymbolType


CHARTS = [
    "fund_return_top20", "popular_stocks_top10", "stock_value_top10",
    "popular_stock_wordcloud", "quarter_holdings_comparison", "fund_size_vs_return",
]


# 选用本机可用中文字体并修正负号显示。
def _configure_chinese_font() -> None:
    candidates = ("PingFang SC", "Hiragino Sans GB", "Noto Sans CJK SC", "Microsoft YaHei", "SimHei")
    installed = {entry.name for entry in font_manager.fontManager.ttflist}
    for name in candidates:
        if name in installed:
            plt.rcParams["font.family"] = name
            break
    plt.rcParams["axes.unicode_minus"] = False


# 没有有效数据时生成解释原因的 HTML。
def _empty_html(path: Path, title: str, message: str) -> None:
    path.write_text(
        "<!doctype html><html lang='zh-CN'><meta charset='utf-8'>"
        f"<title>{title}</title><body style='font-family:sans-serif;padding:32px'>"
        f"<h2>{title}</h2><p>{message}</p></body></html>",
        encoding="utf-8",
    )


# 没有有效数据时生成解释原因的 PNG。
def _empty_png(path: Path, title: str, message: str) -> None:
    fig, ax = plt.subplots(figsize=(10, 5.6), dpi=150)
    ax.axis("off")
    ax.text(0.5, 0.63, title, ha="center", va="center", fontsize=17, weight="bold")
    ax.text(0.5, 0.43, message, ha="center", va="center", fontsize=12, wrap=True)
    fig.savefig(path, bbox_inches="tight", facecolor="white")
    plt.close(fig)


# 为同一空样本同时生成 HTML 和 PNG。
def _save_empty(html_dir: Path, png_dir: Path, key: str, title: str, message: str) -> None:
    _empty_html(html_dir / f"{key}.html", title, message)
    _empty_png(png_dir / f"{key}.png", title, message)


# 标出统计范围和有效样本量。
def _scope_subtitle(scope: str, row_count: int) -> str:
    return f"{scope}；有效样本 {row_count} 条"


# 清理 HTML 行尾多余空格。
def _trim_rendered_html(path: Path) -> None:
    content = path.read_text(encoding="utf-8")
    path.write_text("\n".join(line.rstrip() for line in content.splitlines()) + "\n", encoding="utf-8")


# 用 Pyecharts 生成交互式柱状图。
def _bar_html(
    path: Path, title: str, subtitle: str, labels: list[str], series: list[tuple[str, list[float]]],
    *, horizontal: bool = False, value_axis: str = "数量",
) -> None:
    chart = Bar(init_opts=opts.InitOpts(width="1200px", height="680px", page_title=title))
    chart.add_xaxis(labels)
    for name, values in series:
        chart.add_yaxis(name, values, category_gap="38%", label_opts=opts.LabelOpts(is_show=False))
    if horizontal:
        chart.reversal_axis()
        chart.set_global_opts(
            title_opts=opts.TitleOpts(title=title, subtitle=subtitle),
            xaxis_opts=opts.AxisOpts(name=value_axis, splitline_opts=opts.SplitLineOpts(is_show=True)),
            yaxis_opts=opts.AxisOpts(name="基金"),
            tooltip_opts=opts.TooltipOpts(trigger="axis", axis_pointer_type="shadow"),
            legend_opts=opts.LegendOpts(is_show=len(series) > 1),
            datazoom_opts=[opts.DataZoomOpts(type_="inside"), opts.DataZoomOpts(type_="slider")],
        )
    else:
        chart.set_global_opts(
            title_opts=opts.TitleOpts(title=title, subtitle=subtitle),
            xaxis_opts=opts.AxisOpts(name="类别", axislabel_opts=opts.LabelOpts(rotate=25)),
            yaxis_opts=opts.AxisOpts(name=value_axis, splitline_opts=opts.SplitLineOpts(is_show=True)),
            tooltip_opts=opts.TooltipOpts(trigger="axis", axis_pointer_type="shadow"),
            legend_opts=opts.LegendOpts(is_show=len(series) > 1),
            datazoom_opts=[opts.DataZoomOpts(type_="inside"), opts.DataZoomOpts(type_="slider")],
        )
    chart.render(str(path))
    _trim_rendered_html(path)


# 用 Matplotlib 生成报告可用的静态柱状图。
def _bar_png(
    path: Path, title: str, subtitle: str, labels: list[str], series: list[tuple[str, list[float]]],
    *, horizontal: bool = False, value_axis: str = "数量",
) -> None:
    _configure_chinese_font()
    height = max(5.5, min(12.0, 0.42 * len(labels) + 2.4))
    fig, ax = plt.subplots(figsize=(11, height), dpi=180)
    positions = list(range(len(labels)))
    if horizontal:
        for index, (name, values) in enumerate(series):
            offset = (index - (len(series) - 1) / 2) * 0.72 / max(1, len(series))
            ax.barh([p + offset for p in positions], values, height=0.68 / max(1, len(series)), label=name)
        ax.set_yticks(positions, labels)
        ax.set_xlabel(value_axis)
        ax.invert_yaxis()
    else:
        width = 0.78 / max(1, len(series))
        for index, (name, values) in enumerate(series):
            offset = (index - (len(series) - 1) / 2) * width
            ax.bar([p + offset for p in positions], values, width=width, label=name)
        ax.set_xticks(positions, labels, rotation=28, ha="right")
        ax.set_ylabel(value_axis)
    ax.set_title(f"{title}\n{subtitle}", fontsize=14, pad=15)
    ax.grid(axis="x" if horizontal else "y", alpha=0.22)
    if len(series) > 1:
        ax.legend(frameon=False)
    fig.tight_layout()
    fig.savefig(path, bbox_inches="tight", facecolor="white")
    plt.close(fig)


# 用 Pyecharts 生成交互式散点图。
def _scatter_html(path: Path, title: str, subtitle: str, data: pd.DataFrame) -> None:
    chart = Scatter(init_opts=opts.InitOpts(width="1200px", height="680px", page_title=title))
    chart.add_xaxis(data["fund_size_yi"].astype(float).round(4).tolist())
    chart.add_yaxis("基金组合", data["near_1y_return_pct"].astype(float).round(4).tolist(),
                    symbol_size=12, label_opts=opts.LabelOpts(is_show=False))
    chart.set_global_opts(
        title_opts=opts.TitleOpts(title=title, subtitle=subtitle),
        xaxis_opts=opts.AxisOpts(name="基金规模（亿元）", type_="value"),
        yaxis_opts=opts.AxisOpts(name="近一年收益率（%）", type_="value"),
        tooltip_opts=opts.TooltipOpts(trigger="item"),
        datazoom_opts=[opts.DataZoomOpts(type_="inside"), opts.DataZoomOpts(type_="slider")],
    )
    chart.render(str(path))
    _trim_rendered_html(path)


# 用 Matplotlib 生成静态散点图。
def _scatter_png(path: Path, title: str, subtitle: str, data: pd.DataFrame) -> None:
    _configure_chinese_font()
    fig, ax = plt.subplots(figsize=(10, 6.5), dpi=180)
    ax.scatter(data["fund_size_yi"], data["near_1y_return_pct"], alpha=0.78, s=55, color="#2667a8")
    ax.set_xlabel("基金规模（亿元）")
    ax.set_ylabel("近一年收益率（%）")
    ax.set_title(f"{title}\n{subtitle}", fontsize=14, pad=15)
    ax.grid(alpha=0.22)
    fig.tight_layout()
    fig.savefig(path, bbox_inches="tight", facecolor="white")
    plt.close(fig)


# 从同一套分析表生成六组 HTML 和 PNG。
def generate_all(
    analyses: dict, html_dir: str | Path, png_dir: str | Path, *, scope: str
) -> list[tuple[Path, Path]]:
    """Write six matching HTML/PNG charts; empty inputs produce an explicit notice."""
    html_dir, png_dir = Path(html_dir), Path(png_dir)
    html_dir.mkdir(parents=True, exist_ok=True)
    png_dir.mkdir(parents=True, exist_ok=True)
    _configure_chinese_font()
    generated: list[tuple[Path, Path]] = []

    # 记录已生成图表文件路径。
    def done(key: str) -> None:
        generated.append((html_dir / f"{key}.html", png_dir / f"{key}.png"))

    # 图1：基金收益率排行。
    top_funds = analyses["top_funds"]
    key, title = CHARTS[0], "基金近一年收益率 Top 20"
    if top_funds.empty or not {"fund_name", "near_1y_return_pct"}.issubset(top_funds.columns):
        _save_empty(html_dir, png_dir, key, title, "缺少有效基金收益率数据。")
    else:
        data = top_funds.dropna(subset=["near_1y_return_pct"]).copy().tail(20)
        if data.empty:
            _save_empty(html_dir, png_dir, key, title, "没有可绘制的近一年收益率。")
        else:
            labels = [f"{name} ({code})" for name, code in zip(data["fund_name"], data["fund_code"])]
            values = data["near_1y_return_pct"].astype(float).tolist()
            subtitle = _scope_subtitle(scope, len(data))
            _bar_html(html_dir / f"{key}.html", title, subtitle, labels,
                      [("近一年收益率", values)], horizontal=True, value_axis="收益率（%）")
            _bar_png(png_dir / f"{key}.png", title, subtitle, labels,
                     [("近一年收益率", values)], horizontal=True, value_axis="收益率（%）")
    done(key)

    # 图2：热门重仓股票。
    hot = analyses["hot_stocks"]
    key, title = CHARTS[1], "热门重仓股票 Top 10"
    if hot.empty:
        _save_empty(html_dir, png_dir, key, title, "没有有效的季度前十大持仓记录。")
    else:
        data = hot.head(10).iloc[::-1]
        labels = [f"{name} ({code})" for name, code in zip(data["stock_name"], data["stock_code"])]
        values = data["portfolio_count"].astype(float).tolist()
        subtitle = f"{scope}；按去重后的投资组合计数；{len(data)} 只股票"
        _bar_html(html_dir / f"{key}.html", title, subtitle, labels,
                  [("持有组合数", values)], horizontal=True, value_axis="组合数（个）")
        _bar_png(png_dir / f"{key}.png", title, subtitle, labels,
                 [("持有组合数", values)], horizontal=True, value_axis="组合数（个）")
    done(key)

    # 图3：股票持仓市值。
    values = analyses["stock_values"]
    key, title = CHARTS[2], "重仓股票持仓市值 Top 10"
    latest = analyses.get("meta", {}).get("latest_quarter")
    if values.empty or latest is None:
        _save_empty(html_dir, png_dir, key, title, "没有可汇总的季度持仓市值。")
    else:
        year, quarter = latest
        data = values[(values["report_year"] == year) & (values["report_quarter"] == quarter)]
        data = data.dropna(subset=["holding_value_wan"]).sort_values(
            "holding_value_wan", ascending=False, kind="stable"
        ).head(10).iloc[::-1]
        if data.empty:
            _save_empty(html_dir, png_dir, key, title, f"{year} 年第 {quarter} 季度没有有效市值。")
        else:
            labels = [f"{name} ({code})" for name, code in zip(data["stock_name"], data["stock_code"])]
            amounts = data["holding_value_wan"].astype(float).tolist()
            subtitle = f"{year} 年第 {quarter} 季度；仅汇总披露的前十大；单位：万元"
            _bar_html(html_dir / f"{key}.html", title, subtitle, labels,
                      [("持仓市值", amounts)], horizontal=True, value_axis="持仓市值（万元）")
            _bar_png(png_dir / f"{key}.png", title, subtitle, labels,
                     [("持仓市值", amounts)], horizontal=True, value_axis="持仓市值（万元）")
    done(key)

    # 图4：股票持有频率词云。
    key, title = CHARTS[3], "热门重仓股票词云"
    if hot.empty:
        _save_empty(html_dir, png_dir, key, title, "没有有效股票持有频次，无法生成词云。")
    else:
        words = [(str(row.stock_name), int(row.portfolio_count)) for row in hot.itertuples()
                 if pd.notna(row.stock_name) and int(row.portfolio_count) > 0]
        if not words:
            _save_empty(html_dir, png_dir, key, title, "没有有效股票名称或持有频次。")
        else:
            subtitle = f"{scope}；字号反映去重后的持有组合数"
            chart = WordCloud(init_opts=opts.InitOpts(width="1000px", height="680px", page_title=title))
            chart.add("持有组合数", words, word_size_range=[16, 84], shape=SymbolType.DIAMOND)
            chart.set_global_opts(title_opts=opts.TitleOpts(title=title, subtitle=subtitle))
            chart.render(str(html_dir / f"{key}.html"))
            _trim_rendered_html(html_dir / f"{key}.html")
            _configure_chinese_font()
            fig, ax = plt.subplots(figsize=(11, 7), dpi=180)
            fig.suptitle(f"{title}\n{subtitle}", fontsize=13, y=0.97)
            ax.set_position([0.03, 0.03, 0.94, 0.82])
            ax.set_xlim(0, 1)
            ax.set_ylim(0, 1)
            ax.axis("off")
            fig.canvas.draw()
            renderer = fig.canvas.get_renderer()
            axis_box = ax.get_window_extent(renderer)
            maximum = max(weight for _, weight in words)
            palette = ["#205c8f", "#368c82", "#d28a38", "#9b547a", "#54628b"]
            placed: list[tuple[float, float, float, float]] = []
            for word, weight in sorted(words, key=lambda item: (-item[1], item[0])):
                start_size = 20 + 30 * weight / maximum
                accepted = False
                for scale in (1.0, 0.88, 0.76, 0.64, 0.52):
                    size = start_size * scale
                    prop = FontProperties(size=size)
                    width_px, height_px, descent_px = renderer.get_text_width_height_descent(
                        word, prop, ismath=False
                    )
                    width = width_px / axis_box.width + 0.018
                    height = (height_px + descent_px) / axis_box.height + 0.025
                    for step in range(1800):
                        radius = 0.007 * math.sqrt(step)
                        angle = step * 2.399963229728653
                        x = 0.5 + radius * math.cos(angle)
                        y = 0.52 + radius * 0.78 * math.sin(angle)
                        box = (x - width / 2, y - height / 2, x + width / 2, y + height / 2)
                        if box[0] < 0.01 or box[1] < 0.02 or box[2] > 0.99 or box[3] > 0.98:
                            continue
                        overlaps = any(
                            box[0] < other[2] and box[2] > other[0]
                            and box[1] < other[3] and box[3] > other[1]
                            for other in placed
                        )
                        if not overlaps:
                            ax.text(x, y, word, fontsize=size,
                                    color=palette[len(placed) % len(palette)],
                                    ha="center", va="center", transform=ax.transAxes)
                            placed.append(box)
                            accepted = True
                            break
                    if accepted:
                        break
            if not placed:
                ax.text(0.5, 0.5, "暂无可布局股票词语", ha="center", va="center", transform=ax.transAxes)
            fig.savefig(png_dir / f"{key}.png", bbox_inches="tight", facecolor="white")
            plt.close(fig)
    done(key)

    # 图5：季度持仓对比。
    comparison = analyses["quarter_comparison"]
    key, title = CHARTS[4], "季度 Top 10 持仓比较"
    if comparison.empty or not {"stock_name", "stock_code"}.issubset(comparison.columns):
        _save_empty(html_dir, png_dir, key, title, "两季度没有可比较的共同投资组合持仓记录。")
    else:
        count_cols = [column for column in comparison.columns if column.endswith("_top10_portfolios")]
        if len(count_cols) < 2:
            _save_empty(html_dir, png_dir, key, title, "季度持有组合数列不足，无法比较。")
        else:
            data = comparison.head(10).copy()
            labels = [f"{name} ({code})" for name, code in zip(data["stock_name"], data["stock_code"])]
            series = []
            for column in count_cols[:2]:
                series.append((column.replace("_top10_portfolios", " 持有组合数"),
                               data[column].astype(float).tolist()))
            subtitle = (
                f"{scope}；共同观察到 {analyses.get('meta', {}).get('comparison_portfolios', 0)} 个组合；"
                "统计口径为进入各基金披露前十的组合数"
            )
            _bar_html(html_dir / f"{key}.html", title, subtitle, labels, series,
                      horizontal=False, value_axis="组合数（个）")
            _bar_png(png_dir / f"{key}.png", title, subtitle, labels, series,
                     horizontal=False, value_axis="组合数（个）")
    done(key)

    # 图6：基金规模和收益率；时点不可比时说明原因。
    size_return = analyses["fund_size_return"]
    key, title = CHARTS[5], "基金规模与近一年收益率关系"
    if size_return.empty:
        mismatched = int(analyses.get("meta", {}).get("size_return_time_mismatch_excluded", 0))
        message = (
            f"{mismatched} 个规模/收益样本的截止日期不一致，已排除；没有时点匹配的有效样本。"
            if mismatched else "没有同时具备有效基金规模与收益率的时点匹配投资组合。"
        )
        _save_empty(html_dir, png_dir, key, title, message)
    else:
        subtitle = f"{scope}；每个明确识别的 A/C 份额组最多一个样本；规模单位：亿元"
        _scatter_html(html_dir / f"{key}.html", title, subtitle, size_return)
        _scatter_png(png_dir / f"{key}.png", title, subtitle, size_return)
    done(key)
    return generated


# V1.1：按老师要求输出跨季度股票市值、基金持仓及收益率对比图。
def generate_quarter_extensions(stock_compare: pd.DataFrame, fund_values: pd.DataFrame,
                                returns: pd.DataFrame, html_dir: str | Path,
                                png_dir: str | Path, *, scope: str,
                                quarters: tuple[int, ...]) -> list[tuple[Path, Path]]:
    """返回四对新增图表。空样本生成明确说明，不把缺失当零。"""
    html_dir, png_dir = Path(html_dir), Path(png_dir)
    html_dir.mkdir(parents=True, exist_ok=True)
    png_dir.mkdir(parents=True, exist_ok=True)
    q1, q2 = sorted(quarters)
    outputs: list[tuple[Path, Path]] = []
    specs = [
        ("cross_quarter_stock_values", "跨季度股票前十大持仓合计市值", stock_compare,
         "stock_name", "stock_code", f"q{q1}_value_wan", f"q{q2}_value_wan", "市值（万元）"),
        ("cross_quarter_fund_values", "各基金组合前十大持仓市值", fund_values,
         "fund_name", "portfolio_group", f"q{q1}_value_wan", f"q{q2}_value_wan", "市值（万元）"),
        ("fund_quarter_returns", "基金两个季度区间收益率", returns,
         "fund_name", "fund_code", f"q{q1}_return_pct", f"q{q2}_return_pct", "收益率（%）"),
        ("fund_trailing_1y_returns", "两个季度末近一年收益率", returns,
         "fund_name", "fund_code", f"q{q1}_trailing_1y_pct",
         f"q{q2}_trailing_1y_pct", "收益率（%）"),
    ]
    for key, title, df, name, identity, col1, col2, unit in specs:
        html_file = html_dir / f"{key}.html"
        png_file = png_dir / f"{key}.png"
        if df.empty or not {name, identity, col1, col2}.issubset(df.columns):
            _save_empty(html_dir, png_dir, key, title, "数据不足，无法生成两季度可比图表。")
        else:
            data = df.dropna(subset=[col1, col2]).head(10)
            if data.empty:
                _save_empty(html_dir, png_dir, key, title, "缺少两个季度均有数据的样本，请查看 CSV。")
            else:
                labels = [f"{n} ({i})" for n, i in zip(data[name], data[identity])]
                series = [(f"Q{q1}", data[col1].astype(float).tolist()),
                          (f"Q{q2}", data[col2].astype(float).tolist())]
                subtitle = f"{scope}；有效比较样本 {len(data)} 条"
                if "values" in key:
                    subtitle += "；仅比较前十大持仓，非全部资产"
                elif "trailing" in key:
                    subtitle += "；两个季末的滚动一年收益率，非单季收益"
                else:
                    subtitle += "；区间收益基于累计收益走势估算"
                _bar_html(html_file, title, subtitle, labels, series,
                          horizontal=False, value_axis=unit)
                _bar_png(png_file, title, subtitle, labels, series,
                         horizontal=False, value_axis=unit)
        outputs.append((html_file, png_file))
    return outputs
