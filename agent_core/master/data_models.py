"""
数据模型（从 agent.py 拆分）
包含 StageStatus / StageResult / PipelineData
"""

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, List


class StageStatus(Enum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    SKIPPED = "skipped"


@dataclass
class StageResult:
    """阶段执行结果"""
    stage: str
    status: StageStatus = StageStatus.PENDING
    start_time: float = 0
    end_time: float = 0
    duration_seconds: float = 0
    output_files: List = field(default_factory=list)
    error_message: str = ""
    summary: dict = field(default_factory=dict)


@dataclass
class PipelineData:
    """全链路数据流转容器——内存中传递，无需反复读写JSON"""
    # S1
    project_config: Any = None
    requirements: List = field(default_factory=list)
    weight_config: Any = None
    classification: Any = None

    # S2
    strategy: Any = None
    scope: Any = None
    resource_estimate: Any = None

    # S3
    api_cases: List = field(default_factory=list)
    ui_cases: List = field(default_factory=list)
    perf_scenarios: List = field(default_factory=list)
    security_checks: List = field(default_factory=list)
    openapi_result: Any = None

    # S4
    connectivity: Any = None
    auth_pool: Any = None
    health: Any = None

    # S5
    ui_results: Any = None

    # S6
    api_results: Any = None

    # S7
    perf_results: Any = None
    stability_results: Any = None
    bottleneck_results: Any = None

    # S8
    zap_results: Any = None
    business_vulns: List = field(default_factory=list)
    filtered_alerts: List = field(default_factory=list)
    attack_chains: List = field(default_factory=list)

    # S9
    aggregated_result: Any = None
    quality_score: Any = None
    risk_assessment: Any = None
    release_decision: Any = None

    # S10
    report_data: Any = None
    report_files: dict = field(default_factory=dict)
