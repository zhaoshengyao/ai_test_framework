"""
S3.3 - 性能用例生成器
======================
3种场景模板：baseline / load / stress
"""

from dataclasses import dataclass, field
from typing import Optional


@dataclass
class SLAConfig:
    """SLA配置"""
    avg_response_time_ms: int = 500      # 平均响应时间
    p95_response_time_ms: int = 1000     # P95响应时间
    p99_response_time_ms: int = 2000     # P99响应时间
    error_rate_threshold: float = 0.01   # 错误率阈值
    throughput_rps: int = 100            # 目标吞吐量(请求/秒)


@dataclass
class PerfScenario:
    """性能测试场景"""
    scenario_id: str
    name: str
    scenario_type: str      # baseline / load / stress
    threads: int = 1
    duration_seconds: int = 60
    ramp_up_seconds: int = 10
    endpoints: list = field(default_factory=list)  # 压测API端点
    sla: SLAConfig = field(default_factory=SLAConfig)
    think_time_ms: int = 100
    tags: list = field(default_factory=list)


# 场景模板
SCENARIO_TEMPLATES = {
    "baseline": {
        "threads": 1,
        "duration_seconds": 300,    # 5分钟稳态
        "ramp_up_seconds": 0,       # 单线程无需爬升
        "name_suffix": "基线测试",
    },
    "load": {
        "threads": 50,
        "duration_seconds": 600,    # 10分钟
        "ramp_up_seconds": 60,      # 1分钟爬升
        "name_suffix": "负载测试",
    },
    "stress": {
        "threads": 200,
        "duration_seconds": 300,    # 5分钟
        "ramp_up_seconds": 30,      # 30秒快速爬升
        "name_suffix": "压力测试",
    },
}


class PerfCaseGenerator:
    """
    S3.3 性能用例生成器
    从API端点生成3种性能测试场景
    """

    def __init__(self):
        self.scenarios: list[PerfScenario] = []
        self._scenario_counter = 0

    def generate_from_endpoints(
        self,
        endpoints: list[dict],
        scenario_types: list[str] = None,
        custom_sla: Optional[SLAConfig] = None,
    ) -> list[PerfScenario]:
        """
        从API端点生成性能测试场景

        Args:
            endpoints: API端点列表
            scenario_types: 场景类型列表，默认3种全部
            custom_sla: 自定义SLA配置

        Returns:
            性能测试场景列表
        """
        scenario_types = scenario_types or ["baseline", "load", "stress"]
        sla = custom_sla or SLAConfig()

        for stype in scenario_types:
            template = SCENARIO_TEMPLATES.get(stype, SCENARIO_TEMPLATES["baseline"])
            self._scenario_counter += 1

            scenario = PerfScenario(
                scenario_id=f"PERF-{self._scenario_counter:04d}",
                name=template["name_suffix"],
                scenario_type=stype,
                threads=template["threads"],
                duration_seconds=template["duration_seconds"],
                ramp_up_seconds=template["ramp_up_seconds"],
                endpoints=endpoints,
                sla=sla,
            )
            self.scenarios.append(scenario)

        return self.scenarios
