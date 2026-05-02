"""
S2.4 - 资源估算器
==================
各域单用例平均耗时 × 用例数 / 并行度
"""

from dataclasses import dataclass


@dataclass
class ResourceEstimate:
    """资源估算结果"""
    functional_time: float = 0.0    # 功能测试预估时间(分钟)
    api_time: float = 0.0           # 接口测试预估时间(分钟)
    performance_time: float = 0.0   # 性能测试预估时间(分钟)
    security_time: float = 0.0      # 安全测试预估时间(分钟)
    total_sequential: float = 0.0   # 串行总时间(分钟)
    total_parallel: float = 0.0     # 并行优化后时间(分钟)
    parallel_groups: list = None    # 并行组说明

    def __post_init__(self):
        if self.parallel_groups is None:
            self.parallel_groups = []


# 各域单用例平均耗时(分钟) - 基准值
AVG_TIME_PER_CASE = {
    "functional": 3.0,     # UI用例较慢
    "api": 0.5,            # API用例快速
    "performance": 15.0,   # 性能场景包含预热+稳态
    "security": 5.0,       # 安全扫描用例
}

# 各域默认并行度
DEFAULT_PARALLELISM = {
    "functional": 2,       # UI受限于浏览器实例
    "api": 4,              # API可高并发
    "performance": 1,      # 性能测试独占资源
    "security": 1,         # 安全测试独占资源
}


class ResourceEstimator:
    """
    S2.4 资源估算器
    估算各域测试执行时间，考虑并行优化
    """

    def estimate(
        self,
        case_counts: dict,
        custom_avg_time: dict = None,
        custom_parallelism: dict = None,
    ) -> ResourceEstimate:
        """
        估算测试执行资源

        Args:
            case_counts: 各域用例数 {"functional": 50, "api": 80, ...}
            custom_avg_time: 自定义单用例耗时
            custom_parallelism: 自定义并行度

        Returns:
            ResourceEstimate 资源估算
        """
        avg_time = {**AVG_TIME_PER_CASE, **(custom_avg_time or {})}
        parallelism = {**DEFAULT_PARALLELISM, **(custom_parallelism or {})}

        # 各域时间 = 用例数 × 单用例耗时 / 并行度
        domain_times = {}
        for domain in ["functional", "api", "performance", "security"]:
            count = case_counts.get(domain, 0)
            t = count * avg_time.get(domain, 1.0) / max(parallelism.get(domain, 1), 1)
            domain_times[domain] = round(t, 1)

        # 串行总时间
        total_seq = sum(domain_times.values())

        # 并行优化：S5(functional) || S6(api) 可并行
        parallel_group_time = max(domain_times["functional"], domain_times["api"])
        sequential_time = domain_times["performance"] + domain_times["security"]
        total_par = parallel_group_time + sequential_time

        return ResourceEstimate(
            functional_time=domain_times["functional"],
            api_time=domain_times["api"],
            performance_time=domain_times["performance"],
            security_time=domain_times["security"],
            total_sequential=round(total_seq, 1),
            total_parallel=round(total_par, 1),
            parallel_groups=[
                {"group": ["S5(UI)", "S6(API)"], "time": parallel_group_time},
                {"group": ["S7(性能)"], "time": domain_times["performance"]},
                {"group": ["S8(安全)"], "time": domain_times["security"]},
            ],
        )
