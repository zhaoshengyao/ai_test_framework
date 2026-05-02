"""
S10.1 - 数据加载器
==================
从S1-S9各阶段输出数据中加载报告所需数据
不依赖shared模块，直接接受dict/数据结构输入
"""

from dataclasses import dataclass, field
from typing import Optional, Any


@dataclass
class ProjectInfo:
    """项目信息"""
    name: str = ""
    version: str = ""
    project_type: str = "internal"   # internal/external/saas/financial
    target_url: str = ""
    description: str = ""


@dataclass
class TestScopeInfo:
    """测试范围信息"""
    total_requirements: int = 0
    covered_requirements: int = 0
    coverage_rate: float = 0.0
    in_scope: list = field(default_factory=list)
    out_of_scope: list = field(default_factory=list)


@dataclass
class StrategyInfo:
    """测试策略信息"""
    approach: str = ""
    priority_weights: dict = field(default_factory=dict)
    test_types: list = field(default_factory=list)
    estimated_duration: str = ""


@dataclass
class ReportData:
    """报告完整数据"""
    project: ProjectInfo = field(default_factory=ProjectInfo)
    strategy: StrategyInfo = field(default_factory=StrategyInfo)
    scope: TestScopeInfo = field(default_factory=TestScopeInfo)
    # 各域执行结果
    functional_summary: dict = field(default_factory=dict)
    api_summary: dict = field(default_factory=dict)
    performance_summary: dict = field(default_factory=dict)
    security_summary: dict = field(default_factory=dict)
    # S9 评估结果
    aggregated_result: Any = None   # AggregatedResult
    quality_score: Any = None       # QualityScore
    risk_assessment: Any = None     # RiskAssessment
    release_decision: Any = None    # ReleaseDecisionResult
    # 安全发现
    security_findings: list = field(default_factory=list)
    # 改进建议
    recommendations: list = field(default_factory=list)
    # 环境信息
    environment: dict = field(default_factory=dict)
    # 原始数据（供自定义使用）
    raw_data: dict = field(default_factory=dict)


class DataLoader:
    """
    S10.1 数据加载器
    从S1-S9各阶段输出构建ReportData
    """

    def load_from_dict(self, data: dict) -> ReportData:
        """
        从字典加载全部报告数据

        Args:
            data: 各阶段输出数据字典
                {
                    "project": {"name": ..., "version": ..., ...},
                    "strategy": {...},
                    "scope": {...},
                    "functional_summary": {...},
                    "api_summary": {...},
                    "performance_summary": {...},
                    "security_summary": {...},
                    "aggregated_result": AggregatedResult,
                    "quality_score": QualityScore,
                    "risk_assessment": RiskAssessment,
                    "release_decision": ReleaseDecisionResult,
                    "security_findings": [...],
                    "recommendations": [...],
                    "environment": {...},
                }

        Returns:
            ReportData 报告数据
        """
        report = ReportData()

        # 项目信息
        proj = data.get("project", {})
        if isinstance(proj, dict):
            report.project = ProjectInfo(
                name=proj.get("name", proj.get("project_name", "")),
                version=proj.get("version", ""),
                project_type=proj.get("project_type", "internal"),
                target_url=proj.get("target_url", proj.get("base_url", "")),
                description=proj.get("description", ""),
            )

        # 策略
        strat = data.get("strategy", {})
        if isinstance(strat, dict):
            report.strategy = StrategyInfo(
                approach=strat.get("approach", strat.get("strategy", "")),
                priority_weights=strat.get("priority_weights", strat.get("weights", {})),
                test_types=strat.get("test_types", []),
                estimated_duration=strat.get("estimated_duration", ""),
            )

        # 范围
        scope = data.get("scope", {})
        if isinstance(scope, dict):
            report.scope = TestScopeInfo(
                total_requirements=scope.get("total_requirements", 0),
                covered_requirements=scope.get("covered_requirements", 0),
                coverage_rate=scope.get("coverage_rate", 0.0),
                in_scope=scope.get("in_scope", []),
                out_of_scope=scope.get("out_of_scope", []),
            )

        # 各域执行摘要
        report.functional_summary = data.get("functional_summary", {})
        report.api_summary = data.get("api_summary", {})
        report.performance_summary = data.get("performance_summary", {})
        report.security_summary = data.get("security_summary", {})

        # S9 评估结果（直接传对象）
        report.aggregated_result = data.get("aggregated_result")
        report.quality_score = data.get("quality_score")
        report.risk_assessment = data.get("risk_assessment")
        report.release_decision = data.get("release_decision")

        # 安全发现
        report.security_findings = data.get("security_findings", [])

        # 改进建议
        report.recommendations = data.get("recommendations", [])

        # 环境信息
        report.environment = data.get("environment", {})

        # 原始数据
        report.raw_data = data

        return report

    def load_from_s9(self, aggregated_result, quality_score,
                     risk_assessment, release_decision,
                     project_info: dict = None) -> ReportData:
        """
        从S9评估结果快捷加载

        Args:
            aggregated_result: AggregatedResult
            quality_score: QualityScore
            risk_assessment: RiskAssessment
            release_decision: ReleaseDecisionResult
            project_info: 项目基本信息

        Returns:
            ReportData 报告数据
        """
        data = {
            "aggregated_result": aggregated_result,
            "quality_score": quality_score,
            "risk_assessment": risk_assessment,
            "release_decision": release_decision,
        }
        if project_info:
            data["project"] = project_info

        # 从聚合结果提取各域摘要
        if aggregated_result:
            for domain in ["functional", "api", "performance", "security"]:
                domain_result = getattr(aggregated_result, domain, None)
                if domain_result:
                    data[f"{domain}_summary"] = {
                        "total": domain_result.total,
                        "passed": domain_result.passed,
                        "failed": domain_result.failed,
                        "skipped": domain_result.skipped,
                        "pass_rate": domain_result.pass_rate,
                        "duration_ms": domain_result.duration_ms,
                    }

        # 从风险评估提取安全发现
        if risk_assessment:
            data["security_findings"] = [
                {"name": r.name, "category": r.category,
                 "risk_level": r.risk_level.value, "risk_score": r.risk_score,
                 "description": r.description, "mitigation": r.mitigation}
                for r in risk_assessment.risks if r.category == "security"
            ]

        # 从风险评估提取改进建议
        if risk_assessment:
            data["recommendations"] = [
                {"name": r.name, "mitigation": r.mitigation,
                 "priority": r.risk_level.value, "category": r.category}
                for r in risk_assessment.risks
            ]

        return self.load_from_dict(data)
