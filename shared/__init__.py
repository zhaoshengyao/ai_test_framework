"""
共享数据层
==========
各Skill间通过此目录的JSON文件进行数据传递
路径规范：{run_base_dir}/shared/*.json

设计原则：
  - 每次执行创建独立的 run_YYYYMMDD_HHMMSS/ 目录
  - shared/data/ 存放阶段间传递的 JSON 数据
  - screenshots/ 存放 UI 自动化截图
  - reports/ 存放最终报告（docx/html/dashboard）
  - checkpoints/ 存放断点文件
  - perf/ 存放 JMeter 脚本和结果
"""

import os
import json
from pathlib import Path
from typing import Any, Optional

# 默认共享数据目录（向后兼容，但主流程应通过 init_run_dir 设置）
_PROJECT_ROOT = Path(__file__).parent.parent
_DEFAULT_OUTPUT = _PROJECT_ROOT / "output"
SHARED_DIR = _DEFAULT_OUTPUT / "shared"
_RUN_DIR: Path | None = None  # init_run_dir 设置的执行根目录
_PROJECT_NAME: str = ""  # 从 YAML 配置文件预加载的项目名


def set_project_name(name: str) -> None:
    """设置当前执行的项目名称（从 YAML 配置文件预加载）"""
    global _PROJECT_NAME
    _PROJECT_NAME = name or ""


def get_project_name() -> str:
    """获取当前执行的项目名称"""
    return _PROJECT_NAME


def init_run_dir(base_dir: str | Path | None = None) -> Path:
    """
    初始化一次执行的根目录。
    
    调用此函数后，所有产出物将写入该目录下的子目录中：
      {run_dir}/
        shared/          # 阶段间 JSON 数据传递
        screenshots/     # UI 截图
        reports/         # 最终报告
        checkpoints/     # 断点续跑
        perf/            # JMeter 脚本/结果
        
    Args:
        base_dir: 指定执行根目录。若为 None，自动在 output/ 下创建
                   run_YYYYMMDD_HHMMSS/ 目录。
    
    Returns:
        执行根目录 Path
    """
    global SHARED_DIR, _RUN_DIR

    if base_dir:
        run_dir = Path(base_dir).resolve()
    else:
        run_dir = _DEFAULT_OUTPUT / f"run_{_now()}"

    run_dir.mkdir(parents=True, exist_ok=True)
    SHARED_DIR = run_dir / "shared"
    SHARED_DIR.mkdir(parents=True, exist_ok=True)
    _RUN_DIR = run_dir  # 显式记录 run_dir

    # 预创建标准子目录
    for subdir in ("screenshots", "reports", "checkpoints", "perf", "shared/data"):
        (run_dir / subdir).mkdir(parents=True, exist_ok=True)

    return run_dir


def get_run_dir() -> Path | None:
    """获取当前执行根目录（优先使用显式变量 _RUN_DIR）"""
    if _RUN_DIR is not None:
        return _RUN_DIR
    if SHARED_DIR.name == "shared":
        return SHARED_DIR.parent
    return None


def _now() -> str:
    """返回当前时间的格式化字符串"""
    import time
    return time.strftime("%Y%m%d_%H%M%S")


def ensure_shared_dir() -> Path:
    """确保共享数据目录存在"""
    SHARED_DIR.mkdir(parents=True, exist_ok=True)
    return SHARED_DIR


def write_shared(filename: str, data: Any) -> Path:
    """写入共享数据文件"""
    ensure_shared_dir()
    filepath = SHARED_DIR / filename
    with open(filepath, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    return filepath


def read_shared(filename: str) -> Optional[dict]:
    """读取共享数据文件"""
    filepath = SHARED_DIR / filename
    if not filepath.exists():
        return None
    with open(filepath, "r", encoding="utf-8") as f:
        return json.load(f)


def update_shared(filename: str, updates: dict) -> bool:
    """局部更新共享数据文件"""
    existing = read_shared(filename)
    if existing is None:
        return False
    existing.update(updates)
    write_shared(filename, existing)
    return True
