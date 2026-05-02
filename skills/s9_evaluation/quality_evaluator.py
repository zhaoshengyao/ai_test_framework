"""
S9.2 - 质量评估器
==================
四维加权评分 + 维度内子指标拆分 + 趋势环比 + 波动检测

权重配置（来自S1）：
- internal:  功能55% + 接口25% + 性能10% + 安全10%
- external:  功能30% + 接口20% + 性能25% + 安全25%
- saas:      功能25% + 接口15% + 性能30% + 安全30%
- financial: 功能25% + 接口15% + 性能20% + 安全40%
"""

from dataclasses import dataclass, field
from typing import Optional
import math

from .result_aggregator import AggregatedResult, DomainResult, PriorityBreakdown


# ─────────────────── 预设权重 ───────────────────

PRESET_WEIGHTS = {
    "internal":  {"functional": 0.55, "api": 0.25, "performance": 0.10, "security": 0.10},
    "external":  {"functional": 0.30, "api": 0.20, "performance": 0.25, "security": 0.25},
    "saas":      {"functional": 0.25, "api": 0.15, "performance": 0.30, "security": 0.30},
    "financial": {"functional": 0.25, "api": 0.15, "performance": 0.20, "security": 0.40},
}


# ─────────────────── 数据结构 ───────────────────

@dataclass
class SubMetric:
    """子指标"""
    name: str
    score: float = 0.0
    weight: float = 1.0
    details: dict = field(default_factory=dict)


@dataclass
class DimensionScore:
    """维度评分"""
    dimension: str
    raw_score: float = 0.0       # 原始分 0~100
    weight: float = 0.0          # 权重
    weighted_score: float = 0.0  # 加权分
    grade: str = ""              # 维度等级
    details: dict = field(default_factory=dict)
    sub_metrics: list = field(default_factory=list)  # SubMetric列表
    trend_change: float = 0.0    # 环比变化（正=提升，负=下降）
    volatility: float = 0.0      # 波动系数（标准差/均值）


@dataclass
class QualityScore:
    """质量评分结果"""
    dimensions: list = field(default_factory=list)  # DimensionScore列表
    total_score: float = 0.0     # 总分 0~100
    grade: str = ""              # A/B/C/D/F
    summary: str = ""
    project_type: str = "internal"
    volatility_index: float = 0.0  # 综合波动指数
    trend_direction: str = "stable" # improving / declining / stable


# ─────────────────── 质量评估器 ───────────────────

class QualityEvaluator:
    """
    S9.2 质量评估器
    四维加权评分 + 子指标拆分 + 趋势分析
    """

    def __init__(self, project_type: str = "internal"):
        self.project_type = project_type
        self.weights = PRESET_WEIGHTS.get(project_type, PRESET_WEIGHTS["internal"]).copy()

    def set_weights(self, weights: dict):
        """自定义权重"""
        self.weights = weights

    def evaluate(self, aggregated: AggregatedResult,
                 weights: dict = None,
                 previous_score: QualityScore = None) -> QualityScore:
        """
        执行质量评估

        Args:
            aggregated: 聚合结果
            weights: 评估权重（覆盖默认）
            previous_score: 上次评估结果（用于趋势分析）

        Returns:
            QualityScore 质量评分
        """
        w = weights or self.weights
        dimensions = []

        for dim_name, domain_attr in [("functional", "functional"), ("api", "api"),
                                       ("performance", "performance"), ("security", "security")]:
            domain_result = getattr(aggregated, domain_attr, None)
            weight = w.get(dim_name, 0.0)

            # 计算原始分
            raw_score = self._calc_domain_score(dim_name, domain_result)

            # 子指标拆分
            sub_metrics = self._calc_sub_metrics(dim_name, domain_result)

            # 加权分
            weighted_score = round(raw_score * weight, 2)

            # 维度等级
            dim_grade = self._score_to_grade(raw_score)

            # 趋势环比
            trend_change = 0.0
            volatility = 0.0
            if previous_score:
                prev_dim = next((d for d in previous_score.dimensions
                                 if d.dimension == dim_name), None)
                if prev_dim:
                    trend_change = round(raw_score - prev_dim.raw_score, 2)
                    volatility = self._calc_volatility(raw_score, prev_dim.raw_score)

            dimensions.append(DimensionScore(
                dimension=dim_name,
                raw_score=round(raw_score, 2),
                weight=weight,
                weighted_score=weighted_score,
                grade=dim_grade,
                details={
                    "pass_rate": domain_result.pass_rate if domain_result else 0,
                    "total": domain_result.total if domain_result else 0,
                    "passed": domain_result.passed if domain_result else 0,
                    "failed": domain_result.failed if domain_result else 0,
                },
                sub_metrics=sub_metrics,
                trend_change=trend_change,
                volatility=volatility,
            ))

        total = sum(d.weighted_score for d in dimensions)
        grade = self._score_to_grade(total)

        # 综合波动指数
        volatility_index = self._calc_overall_volatility(dimensions)

        # 趋势方向
        trend_direction = self._determine_trend_direction(dimensions)

        # 摘要
        summary = self._build_summary(dimensions, total, grade)

        return QualityScore(
            dimensions=dimensions,
            total_score=round(total, 2),
            grade=grade,
            summary=summary,
            project_type=self.project_type,
            volatility_index=volatility_index,
            trend_direction=trend_direction,
        )

    # ────────── 域分数计算 ──────────

    def _calc_domain_score(self, dim_name: str, domain_result: DomainResult) -> float:
        """
        计算域分数，不同域有不同计算逻辑：
        - functional/api: 通过率 × 100 + P0加权加成
        - performance: SLA达标率（从details提取）或通过率
        - security: 漏洞扣分制（100 - 扣分）或通过率
        """
        if not domain_result or domain_result.total == 0:
            return 0.0

        base_score = domain_result.pass_rate * 100

        if dim_name in ("functional", "api"):
            # P0加权加成：P0通过率占比更高
            if domain_result.priority_breakdown:
                pb = domain_result.priority_breakdown
                if pb.p0_total > 0:
                    # P0占50%权重，P1占30%，P2占20%
                    p0_rate = pb.p0_pass_rate * 50
                    p1_rate = pb.p1_pass_rate * 30
                    p2_rate = pb.p2_pass_rate * 20
                    priority_score = p0_rate + p1_rate + p2_rate
                    # 混合：基础分60% + 优先级分40%
                    base_score = base_score * 0.6 + priority_score * 0.4

        elif dim_name == "performance":
            # 性能域：检查SLA达标率
            sla_rate = domain_result.details.get("sla_pass_rate",
                       domain_result.details.get("sla_compliance", None))
            if sla_rate is not None:
                # SLA达标率占60%，用例通过率占40%
                base_score = sla_rate * 100 * 0.6 + base_score * 0.4

        elif dim_name == "security":
            # 安全域：漏洞扣分制
            vulnerabilities = domain_result.details.get("vulnerabilities",
                              domain_result.details.get("alerts", []))
            if isinstance(vulnerabilities, list) and vulnerabilities:
                deduction = 0
                severity_deduction = {"critical": 25, "high": 15, "medium": 8, "low": 3, "info": 0}
                for vuln in vulnerabilities:
                    severity = vuln.get("severity", vuln.get("risk", "info")) if isinstance(vuln, dict) else "info"
                    deduction += severity_deduction.get(severity, 0)
                base_score = max(0, 100 - deduction)

        return min(100.0, base_score)

    # ────────── 子指标拆分 ──────────

    def _calc_sub_metrics(self, dim_name: str, domain_result: DomainResult) -> list[SubMetric]:
        """计算维度内子指标"""
        metrics = []

        if not domain_result or domain_result.total == 0:
            return metrics

        # 通用子指标：通过率
        metrics.append(SubMetric(
            name="通过率", score=round(domain_result.pass_rate * 100, 2),
            weight=0.4,
            details={"passed": domain_result.passed, "total": domain_result.total},
        ))

        # 优先级子指标（功能/接口域）
        if dim_name in ("functional", "api") and domain_result.priority_breakdown:
            pb = domain_result.priority_breakdown
            if pb.p0_total > 0:
                metrics.append(SubMetric(
                    name="P0通过率", score=round(pb.p0_pass_rate * 100, 2), weight=0.3,
                    details={"passed": pb.p0_passed, "total": pb.p0_total},
                ))
            if pb.p1_total > 0:
                metrics.append(SubMetric(
                    name="P1通过率", score=round(pb.p1_pass_rate * 100, 2), weight=0.2,
                    details={"passed": pb.p1_passed, "total": pb.p1_total},
                ))
            if pb.p2_total > 0:
                metrics.append(SubMetric(
                    name="P2通过率", score=round(pb.p2_pass_rate * 100, 2), weight=0.1,
                    details={"passed": pb.p2_passed, "total": pb.p2_total},
                ))

        # 性能域子指标
        elif dim_name == "performance":
            details = domain_result.details
            sla_rate = details.get("sla_pass_rate", details.get("sla_compliance", None))
            if sla_rate is not None:
                metrics.append(SubMetric(
                    name="SLA达标率", score=round(sla_rate * 100, 2), weight=0.3,
                    details={"raw": sla_rate},
                ))
            avg_rt = details.get("avg_response_time", details.get("avg_rt", None))
            if avg_rt is not None:
                # 响应时间评分：100ms以下满分，每增加100ms扣5分
                rt_score = max(0, 100 - max(0, (avg_rt - 100)) / 100 * 5)
                metrics.append(SubMetric(
                    name="响应时间", score=round(rt_score, 2), weight=0.2,
                    details={"avg_ms": avg_rt},
                ))
            error_rate = details.get("error_rate", None)
            if error_rate is not None:
                metrics.append(SubMetric(
                    name="错误率", score=round((1 - error_rate) * 100, 2), weight=0.1,
                    details={"error_rate": error_rate},
                ))

        # 安全域子指标
        elif dim_name == "security":
            details = domain_result.details
            vuln_count = details.get("vulnerability_count", details.get("alert_count", None))
            if vuln_count is not None:
                vuln_score = max(0, 100 - vuln_count * 5)
                metrics.append(SubMetric(
                    name="漏洞数", score=round(vuln_score, 2), weight=0.3,
                    details={"count": vuln_count},
                ))
            high_vulns = details.get("high_critical_count",
                         details.get("high_count", 0) + details.get("critical_count", 0))
            if high_vulns:
                hv_score = max(0, 100 - high_vulns * 15)
                metrics.append(SubMetric(
                    name="高危漏洞", score=round(hv_score, 2), weight=0.2,
                    details={"count": high_vulns},
                ))

        # 缺陷密度子指标
        if domain_result.defect_density and domain_result.defect_density.density > 0:
            dd = domain_result.defect_density
            # 缺陷密度评分：0为满分，每0.1扣10分
            dd_score = max(0, 100 - dd.density * 1000)
            metrics.append(SubMetric(
                name="缺陷密度", score=round(dd_score, 2), weight=0.1,
                details={"density": dd.density, "defects": dd.total_defects},
            ))

        return metrics

    # ────────── 趋势分析 ──────────

    def _calc_volatility(self, current: float, previous: float) -> float:
        """计算两点间波动系数（简化标准差/均值）"""
        mean = (current + previous) / 2
        if mean == 0:
            return 0.0
        variance = ((current - mean) ** 2 + (previous - mean) ** 2) / 2
        std_dev = math.sqrt(variance)
        return round(std_dev / mean, 4) if mean > 0 else 0.0

    def _calc_overall_volatility(self, dimensions: list[DimensionScore]) -> float:
        """综合波动指数：各维度波动系数的加权平均"""
        if not dimensions:
            return 0.0
        total_weight = sum(d.weight for d in dimensions if d.weight > 0)
        if total_weight == 0:
            return 0.0
        weighted_vol = sum(d.volatility * d.weight for d in dimensions)
        return round(weighted_vol / total_weight, 4)

    def _determine_trend_direction(self, dimensions: list[DimensionScore]) -> str:
        """判断趋势方向"""
        changes = [d.trend_change for d in dimensions if d.weight > 0]
        if not changes:
            return "stable"
        weighted_sum = sum(d.trend_change * d.weight for d in dimensions if d.weight > 0)
        if weighted_sum > 2:
            return "improving"
        elif weighted_sum < -2:
            return "declining"
        return "stable"

    # ────────── 工具方法 ──────────

    def _score_to_grade(self, score: float) -> str:
        """分数转等级"""
        if score >= 90:
            return "A"
        elif score >= 80:
            return "B"
        elif score >= 70:
            return "C"
        elif score >= 60:
            return "D"
        return "F"

    def _build_summary(self, dimensions: list[DimensionScore],
                        total: float, grade: str) -> str:
        """构建评分摘要"""
        DIMENSION_ZH = {"functional": "功能", "api": "接口", "performance": "性能", "security": "安全"}
        parts = [f"总分{total:.1f}({grade})"]
        dim_parts = []
        for d in dimensions:
            trend_str = ""
            if d.trend_change > 0:
                trend_str = f"↑{d.trend_change:.1f}"
            elif d.trend_change < 0:
                trend_str = f"↓{abs(d.trend_change):.1f}"
            dim_name = DIMENSION_ZH.get(d.dimension, d.dimension)
            dim_parts.append(f"{dim_name}{d.raw_score:.0f}×{d.weight:.0%}{trend_str}")
        parts.append(" + ".join(dim_parts))
        return "，".join(parts)
