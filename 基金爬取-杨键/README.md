# FundScope V1.1

面向基金数据分析课程项目的 Python 3.11 管线：东方财富排行榜与基金资料、AKShare 季度持仓和可选实时行情，经 Pandas 清洗、统计后生成 Pyecharts HTML 与 Matplotlib PNG。

## 项目结构

```text
FundScope/
├── main.py
├── config.py
├── requirements.txt
├── src/                       # crawler / cleaner / analyzer / visualizer
├── data/raw/                  # 原始数据快照及历史课程 CSV
├── data/cleaned/              # 清洗后的基金、持仓、质量报告
├── data/analysis/             # 分析结果 CSV
├── output/html/               # 交互式图表
├── output/png/                # 报告/PPT 图片
├── logs/
├── tests/
├── classwork/                 # 独立课堂作业：跨季度股票市值与标签
├── docs/
├── history/                   # 原始脚本
└── runs/                      # 每次运行的配置、数据、图表和日志
```

## 运行

首次克隆后，可以使用 Python 3.11 创建环境并安装依赖：

```bash
python3.11 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
```

项目优先复用项目根目录的 `.venv`。在 PyCharm 中将项目解释器设为 `.venv/bin/python`，打开 `main.py` 并运行。命令行运行方式：

```bash
.venv/bin/python main.py
```

每次运行会在 `runs/` 中创建新目录，不覆盖旧结果；并按运行编号将 CSV、图表和日志归档到对应的 `data/`、`output/` 和 `logs/` 子目录。网络接口不可用时会把失败阶段、原因和尝试次数写入失败 CSV/日志，不会伪造接口数据。

调整采集范围请编辑 `config.py` 中的 `CONFIG`：默认 2026 年第 1、2 季度、股票型基金、排行榜 1 页、处理前 10 只、尝试获取当前行情。扩展测试规模可将 `top_n` 改为 100，将 `page_count` 改为 2。

## 统计口径和字段

- 基金代码与股票代码均以 6 位文本保存，保留前导零。
- 只纳入配置年份与季度的报告持仓；基金报告日期和行情抓取时间分别记录。
- 持股数单位为万股，持仓市值单位为万元，基金规模转换为亿元，股票现价为人民币元。
- 当前行情不是季度末价格，报告和图表均注明这一点。
- 只对基金名称明确以 A/C 结尾的份额按去掉后缀后的名称归组。收益榜每组保留近一年收益率较高的份额；规模/收益散点每组保留规模较大的份额。跨份额、同一季度、同一股票的重复持仓保留报告市值较大的一条；未识别为 A/C 份额的基金仍按基金代码区分。统计结果和元数据说明了这一处理口径。
- 股票热度按选择季度内去重后的投资组合计数；股票市值按报告季度分别汇总披露的前十大持仓。未披露在前十名不代表该基金完全没有持有该股票。
- 空值保持为空/NaN，不会填成 0。基金规模/收益散点只保留规模截止日与排行榜收益截止日相同的样本；日期不一致时排除该样本并在图表中提示，避免混合时点。

主要清洗与分析 CSV 在每次运行目录的 `raw/`、`cleaned/`、`analysis/` 中；同名文件也会按 run ID 归档到项目的 `data/`。HTML 图表由 Pyecharts 生成，浏览器查看交互效果时需要可以访问其图表资源 CDN。

## 验证

单元测试使用明确标注的内存测试表，不把测试数据当成真实采集结果：

```bash
.venv/bin/python -m unittest discover -s tests -v
```

实际联网采集需运行 `main.py`。成功采集数量、各季度记录数、失败阶段和实际生成的文件保存在每次运行目录的 `run_status.json`、日志及 CSV 中。

实验过程与真实历史文件说明见 `docs/实验过程记录.md`。


## 老师最新要求（跨季度合并）

V1.1 在既有六组图表基础上增加四组 HTML/PNG，并额外输出如下真实数据表：

- analysis/cross_quarter_stock_values.csv：按股票代码合并 Q1/Q2 重仓股票持有组合数量、总市值及变化率。
- analysis/cross_quarter_fund_values.csv：按基金投资组合合并 Q1/Q2 前十大持仓总市值。
- analysis/fund_quarter_returns.csv：各基金份额两个季度的区间收益率、季度末滚动一年收益率及两季复利收益。
- raw/fund_return_history.csv：AKShare 成立以来累计收益率的真实历史观测值。
- raw/historical_return_failures.csv：历史接口失败信息。

历史收益率来自 AKShare 东方财富“累计收益率走势-成立来”接口，通过同一基金份额在不同交易日期的累计收益指数比值计算。它是**历史数据估算值**，需要核验分红、复权、官方报告口径。**区间季度收益与季末近一年收益率严格分开**；缺失数据留空，不用当前排行榜收益率冒充历史收益。前十大持仓的合计市值也不等于基金总资产规模。

全部结果仍按本次 runs/时间戳 归档；旧版分支 develop/fundscope-v1 原封不动保留。
代码对照与老师版风险详见 docs/老师最新版代码对照.md。

## 独立课堂作业：股票流通市值及四分类标签

本练习单独放在 [classwork/](classwork/README.md)，不修改正式分析程序，也不必重新抓取基金持仓。优先读取 `runs/` 中最近一次标记为 complete 的清洗后持仓数据；仓库中保留的 20261106-084354-807194 已有快照可作为输入。

```bash
.venv/bin/python classwork/stock_label_homework.py --limit 5
.venv/bin/python classwork/stock_label_homework.py
.venv/bin/python -m unittest discover -s classwork/tests -v
```

结果保存在 `classwork/output/runs/` 下的独立时间戳目录，包含季度持仓与市值合并、股票历史行情与标签、失败与缺失说明及数据检查报告。默认不提交生成目录。真实课堂运行记录及数据局限见 [课堂作业运行记录](docs/课堂作业运行记录.md)。

历史版本保留在开发分支，main 用于课程提交。原有历史快照、代码和可视化文件均保留。
