"""
S9 - 测试评估
==============
模块：结果聚合器 / 质量评估器(四维加权+子指标) / 风险评估器(矩阵+残余风险+趋势) / 发布决策器(9规则+置信度)
"""

from .result_aggregator import (
    ResultAggregator,
    AggregatedResult,
    DomainResult,
    PriorityBreakdown,
    DefectDensity,
    TrendPoint,
    AnomalyAlert,
    ANOMALY_THRESHOLDS,
)
from .quality_evaluator import (
    QualityEvaluator,
    QualityScore,
    DimensionScore,
    SubMetric,
    PRESET_WEIGHTS,
)
from .risk_assessor import (
    RiskAssessor,
    RiskAssessment,
    RiskItem,
    RiskLevel,
    RiskMatrix,
    RiskTrend,
    MITIGATION_TEMPLATES,
)
from .release_decider import (
    ReleaseDecider,
    ReleaseDecision,
    ReleaseDecisionResult,
    DecisionRule,
    ConditionalRequirement,
    DecisionAuditEntry,
    DECISION_RULES,
    RISK_APPETITE_THRESHOLDS,
)

__all__ = [
    # 聚合器
    "ResultAggregator", "AggregatedResult", "DomainResult",
    "PriorityBreakdown", "DefectDensity", "TrendPoint",
    "AnomalyAlert", "ANOMALY_THRESHOLDS",
    # 质量评估
    "QualityEvaluator", "QualityScore", "DimensionScore",
    "SubMetric", "PRESET_WEIGHTS",
    # 风险评估
    "RiskAssessor", "RiskAssessment", "RiskItem",
    "RiskLevel", "RiskMatrix", "RiskTrend", "MITIGATION_TEMPLATES",
    # 发布决策
    "ReleaseDecider", "ReleaseDecision", "ReleaseDecisionResult",
    "DecisionRule", "ConditionalRequirement", "DecisionAuditEntry",
    "DECISION_RULES", "RISK_APPETITE_THRESHOLDS",
]
