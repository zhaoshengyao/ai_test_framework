"""
S7 - 性能测试
==============
模块：
- S7.1 JMX生成器：从场景配置自动生成 JMeter .jmx 文件
- S7.2 JMeter控制器：调用JMeter执行 + JTL解析 + 指标聚合 + 预热/稳态切分
- S7.3 CV稳态检测器：双因子稳态判定（CV+趋势）+ 异常值过滤 + 可信度评估
- S7.4 偏相关瓶颈分析器：矩阵求逆法偏相关 + VIF共线性 + 虚假相关识别

数据结构：
- HTTPEndpoint / ThreadGroupConfig / ThinkTimeConfig / CSVDataSetConfig / JMXConfig
- SampleResult / MetricAggregation / PhaseResult / JMeterResult
- StabilityResult
- BottleneckIndicator / PartialCorrResult
"""

from .jmx_generator import (
    JMXGenerator,
    HTTPEndpoint,
    ThreadGroupConfig,
    ThinkTimeConfig,
    CSVDataSetConfig,
    TransactionConfig,
    JMXConfig,
)
from .jmeter_controller import (
    JMeterController,
    JTLParser,
    MetricsAggregator,
    PhaseSplitter,
    SampleResult,
    MetricAggregation,
    PhaseResult,
    JMeterResult,
)
from .cv_stability_detector import (
    CVStabilityDetector,
    StabilityResult,
)
from .partial_corr_analyzer import (
    PartialCorrelationAnalyzer,
    BottleneckIndicator,
    PartialCorrResult,
)

__all__ = [
    # S7.1 JMX
    "JMXGenerator",
    "HTTPEndpoint",
    "ThreadGroupConfig",
    "ThinkTimeConfig",
    "CSVDataSetConfig",
    "TransactionConfig",
    "JMXConfig",
    # S7.2 JMeter Controller
    "JMeterController",
    "JTLParser",
    "MetricsAggregator",
    "PhaseSplitter",
    "SampleResult",
    "MetricAggregation",
    "PhaseResult",
    "JMeterResult",
    # S7.3 CV Stability
    "CVStabilityDetector",
    "StabilityResult",
    # S7.4 Partial Correlation
    "PartialCorrelationAnalyzer",
    "BottleneckIndicator",
    "PartialCorrResult",
]
