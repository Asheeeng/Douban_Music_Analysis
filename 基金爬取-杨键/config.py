"""FundScope 配置。修改本文件即可调整一次正式运行的采集范围。"""
from dataclasses import asdict, dataclass
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent


@dataclass(frozen=True)
class Settings:
    # 分析年度。
    year: int = 2026
    # 分析季度，默认 Q1 和 Q2。
    quarters: tuple[int, ...] = (1, 2)
    # 股票型基金筛选参数。
    fund_type: str = "gp"
    # 排行榜页数。
    page_count: int = 1
    # 实际采集的基金数量。
    top_n: int = 10
    # 是否抓取当前股价（不是季末价格）。
    fetch_live_quotes: bool = True
    # 接口调用最大尝试次数。
    max_retries: int = 3
    request_timeout: int = 18
    request_gap_seconds: tuple[float, float] = (1.0, 2.0)

    # 定义数据文件的保存根目录。
    @property
    def data_dir(self) -> Path:
        return ROOT_DIR / "data"

    # 定义图表文件的保存根目录。
    @property
    def output_dir(self) -> Path:
        return ROOT_DIR / "output"

    # 将配置转换为可序列化的字典，保存运行快照。
    def as_json(self) -> dict:
        result = asdict(self)
        result["quarters"] = list(self.quarters)
        result["request_gap_seconds"] = list(self.request_gap_seconds)
        return result


CONFIG = Settings()

QUARTER_END = {1: "03-31", 2: "06-30", 3: "09-30", 4: "12-31"}
