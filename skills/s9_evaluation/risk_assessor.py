"""
S9.3 - 风险评估器
==================
影响×概率矩阵 + 残余风险量化 + 5×5矩阵可视化 + 趋势追踪 + 缓解建议
"""

import math
from dataclasses import dataclass, field
from enum import Enum
from typing import Optional


# ─────────────────── 数据结构 ───────────────────

class RiskLevel(Enum):
    MINIMAL = "minimal"     # 1 - 可忽略
    LOW = "low"             # 2 - 低
    MEDIUM = "medium"       # 3 - 中
    HIGH = "high"           # 4 - 高
    CRITICAL = "critical"   # 5 - 严重


@dataclass
class RiskItem:
    """风险项"""
    name: str
    category: str            # functional / api / performance / security / overall
    impact: int = 1          # 影响度 1~5
    probability: int = 1     # 概率 1~5
    risk_score: float = 0.0  # 风险分数 = impact × probability
    risk_level: RiskLevel = RiskLevel.MINIMAL
    description: str = ""
    mitigation: str = ""     # 缓解建议
    residual_risk: float = 0.0  # 残余风险（缓解后）
    owner: str = ""          # 风险负责人


@dataclass
class RiskMatrix:
    """5×5风险矩阵"""
    # matrix[impact][probability] = count
    matrix: dict = field(default_factory=dict)
    total_risks: int = 0
    matrix_visual: str = ""   # 可视化字符串


@dataclass
class RiskTrend:
    """风险趋势"""
    previous_total_risks: int = 0
    current_total_risks: int = 0
    previous_avg_score: float = 0.0
    current_avg_score: float = 0.0
    new_risks: list = field(default_factory=list)     # 新增风险
    resolved_risks: list = field(default_factory=list) # 已缓解风险
    trend_direction: str = "stable"  # improving / declining / stable


@dataclass
class RiskAssessment:
    """风险评估结果"""
    risks: list = field(default_factory=list)  # RiskItem列表
    overall_risk_level: RiskLevel = RiskLevel.MINIMAL
    risk_matrix: Optional[RiskMatrix] = None
    top_risks: list = field(default_factory=list)    # Top5风险
    residual_risk_score: float = 0.0    # 总残余风险分
    risk_coverage: float = 0.0          # 风险覆盖率（有缓解建议的风险占比）
    trend: Optional[RiskTrend] = None
    summary: str = ""


# ─────────────────── 缓解建议模板 ───────────────────

MITIGATION_TEMPLATES = {
    "functional": {
        "default": "修复失败用例，增加回归测试覆盖",
        "p0_fail": "P0用例失败需立即修复，阻塞发布",
        "low_pass_rate": "核心功能通过率不达标，需逐条分析失败原因并修复",
    },
    "api": {
        "default": "修复接口缺陷，补充接口测试用例",
        "low_pass_rate": "接口通过率低，检查接口变更和兼容性问题",
        "contract_violation": "接口契约不一致，需对齐前后端接口定义",
    },
    "performance": {
        "default": "优化性能瓶颈，调整资源配置",
        "sla_fail": "性能SLA不达标，需进行性能调优和容量规划",
        "high_response_time": "响应时间过长，排查慢查询和资源瓶颈",
    },
    "security": {
        "default": "修复安全漏洞，加强安全防护",
        "idor": "IDOR越权漏洞需立即修复，实施严格的权限校验",
        "sensitive_data": "敏感数据泄露需脱敏处理，检查数据返回逻辑",
        "rate_limit": "限流缺失需添加API限流策略",
    },
    "overall": {
        "default": "综合风险较高，建议暂停发布进行整改",
        "quality_low": "质量评分不达标，需系统性地提升测试通过率",
    },
}


# ─────────────────── 风险评估器 ───────────────────

class RiskAssessor:
    """
    S9.3 风险评估器
    基于影响×概率矩阵评估风险，支持残余风险量化和趋势追踪
    """

    def assess(self, aggregated_result, quality_score,
               security_findings: list = None,
               previous_assessment: RiskAssessment = None) -> RiskAssessment:
        """
        执行风险评估

        Args:
            aggregated_result: 聚合执行结果
            quality_score: 质量评分
            security_findings: 安全发现列表
            previous_assessment: 上次风险评估（用于趋势对比）

        Returns:
            RiskAssessment 风险评估
        """
        assessment = RiskAssessment()

        # 1. 基于失败用例生成风险项
        risks = self._analyze_failures(aggregated_result)
        assessment.risks.extend(risks)

        # 2. 基于安全发现生成风险项
        if security_findings:
            sec_risks = self._analyze_security_findings(security_findings)
            assessment.risks.extend(sec_risks)

        # 3. 基于质量评分生成风险项
        quality_risk = self._analyze_quality(quality_score)
        if quality_risk:
            assessment.risks.append(quality_risk)

        # 4. 基于异常检测生成风险项（来自聚合结果）
        anomaly_risks = self._analyze_anomalies(aggregated_result)
        assessment.risks.extend(anomaly_risks)

        # 5. 计算风险分数和等级
        for risk in assessment.risks:
            risk.risk_score = risk.impact * risk.probability
            risk.risk_level = self._score_to_level(risk.risk_score)

        # 6. 生成缓解建议
        for risk in assessment.risks:
            if not risk.mitigation:
                risk.mitigation = self._generate_mitigation(risk)

        # 7. 排序取Top5
        assessment.risks.sort(key=lambda r: r.risk_score, reverse=True)
        assessment.top_risks = assessment.risks[:5]

        # 8. 综合风险等级
        if assessment.top_risks:
            max_score = max(r.risk_score for r in assessment.top_risks)
            assessment.overall_risk_level = self._score_to_level(max_score)

        # 9. 风险矩阵
        assessment.risk_matrix = self._build_risk_matrix(assessment.risks)

        # 10. 残余风险计算
        assessment.residual_risk_score = self._calc_residual_risk(assessment.risks)

        # 11. 风险覆盖率
        mitigated_count = sum(1 for r in assessment.risks if r.mitigation)
        assessment.risk_coverage = round(
            mitigated_count / max(len(assessment.risks), 1), 4
        )

        # 12. 趋势分析
        if previous_assessment:
            assessment.trend = self._analyze_trend(assessment, previous_assessment)

        # 13. 摘要
        assessment.summary = self._build_summary(assessment)

        return assessment

    # ────────── 风险分析 ──────────

    def _analyze_failures(self, aggregated) -> list[RiskItem]:
        """分析失败用例生成风险"""
        risks = []
        for domain in ["functional", "api", "performance", "security"]:
            result = getattr(aggregated, domain, None)
            if not result or result.failed <= 0:
                continue

            # 影响度：基于失败数（对数缩放避免极端值）
            impact = min(5, max(1, round(1 + math.log2(max(result.failed, 1)))))
            # 概率：基于失败率
            fail_rate = result.failed / max(result.total, 1)
            probability = min(5, max(1, round(fail_rate * 10)))

            # 检查P0优先级
            p0_info = ""
            if result.priority_breakdown and result.priority_breakdown.p0_failed > 0:
                p0_info = f"（P0失败{result.priority_breakdown.p0_failed}个）"
                impact = max(impact, 4)  # P0失败至少影响度4

            DIMENSION_ZH = {"functional": "功能", "api": "接口", "performance": "性能", "security": "安全"}
            dim_zh = DIMENSION_ZH.get(domain, domain)
            risks.append(RiskItem(
                name=f"{dim_zh}测试失败",
                category=domain,
                impact=impact,
                probability=probability,
                description=f"{dim_zh}域失败{result.failed}个用例{p0_info}，"
                           f"失败率{fail_rate:.1%}",
            ))
        return risks

    def _analyze_security_findings(self, findings: list) -> list[RiskItem]:
        """分析安全发现生成风险"""
        risks = []
        severity_map = {"critical": 5, "high": 4, "medium": 3, "low": 2, "info": 1}
        vuln_type_map = {
            "idor": "idor", "insecure_direct_object": "idor",
            "price_manipulation": "price_manipulation",
            "sensitive_data": "sensitive_data", "information_disclosure": "sensitive_data",
            "rate_limit": "rate_limit", "missing_rate_limit": "rate_limit",
            "xss": "xss", "sql_injection": "sqli",
            "csrf": "csrf",
        }

        for finding in findings[:15]:  # 最多15个
            if not isinstance(finding, dict):
                continue
            severity = finding.get("severity", finding.get("risk", "medium"))
            severity = str(severity).lower()
            impact = severity_map.get(severity, 3)

            # 概率基于漏洞类型（认证类更容易被利用）
            vuln_type = finding.get("type", finding.get("vuln_type", "")).lower()
            probability = 3  # 默认中等概率
            if any(auth_kw in vuln_type for auth_kw in ["idor", "auth", "csrf"]):
                probability = 4  # 认证类漏洞更易被利用
            if severity in ("critical", "high"):
                probability = max(probability, 4)

            # 确定缓解类型
            mitigation_type = "default"
            for key, val in vuln_type_map.items():
                if key in vuln_type:
                    mitigation_type = val
                    break

            risks.append(RiskItem(
                name=finding.get("name", finding.get("alert", "安全发现")),
                category="security",
                impact=impact,
                probability=probability,
                description=finding.get("description", finding.get("desc", "")),
                owner=finding.get("owner", ""),
            ))
        return risks

    def _analyze_quality(self, quality_score) -> Optional[RiskItem]:
        """分析质量评分风险"""
        if quality_score.total_score < 60:
            return RiskItem(
                name="质量评分不达标",
                category="overall",
                impact=5,
                probability=5,
                description=f"总分{quality_score.total_score}，等级{quality_score.grade}，"
                           f"远低于发布标准(60分)",
            )
        elif quality_score.total_score < 80:
            return RiskItem(
                name="质量评分偏低",
                category="overall",
                impact=3,
                probability=3,
                description=f"总分{quality_score.total_score}，等级{quality_score.grade}，"
                           f"低于推荐标准(80分)",
            )
        return None

    def _analyze_anomalies(self, aggregated) -> list[RiskItem]:
        """基于异常检测结果生成风险项"""
        risks = []
        anomalies = getattr(aggregated, "anomalies", [])
        for anomaly in anomalies:
            impact = 4 if anomaly.severity == "critical" else 2
            probability = 3  # 异常已发生，概率为3
            risks.append(RiskItem(
                name=f"{anomaly.domain}异常-{anomaly.metric}",
                category=anomaly.domain,
                impact=impact,
                probability=probability,
                description=anomaly.message,
            ))
        return risks

    # ────────── 缓解建议 ──────────

    def _generate_mitigation(self, risk: RiskItem) -> str:
        """生成缓解建议"""
        templates = MITIGATION_TEMPLATES.get(risk.category, {})
        # 根据风险特征匹配模板
        name_lower = risk.name.lower()
        desc_lower = risk.description.lower()

        for key, template in templates.items():
            if key == "default":
                continue
            if key in name_lower or key.replace("_", " ") in desc_lower:
                return template

        return templates.get("default", "需要进一步分析和处理")

    # ────────── 残余风险 ──────────

    def _calc_residual_risk(self, risks: list[RiskItem]) -> float:
        """
        计算总残余风险分
        残余风险 = 原风险分 × 缓解系数
        缓解系数：有缓解建议=0.4，无=1.0
        """
        total_residual = 0.0
        for risk in risks:
            mitigation_factor = 0.4 if risk.mitigation else 1.0
            risk.residual_risk = round(risk.risk_score * mitigation_factor, 2)
            total_residual += risk.residual_risk
        return round(total_residual, 2)

    # ────────── 趋势分析 ──────────

    def _analyze_trend(self, current: RiskAssessment,
                       previous: RiskAssessment) -> RiskTrend:
        """风险趋势分析"""
        trend = RiskTrend()

        trend.previous_total_risks = len(previous.risks)
        trend.current_total_risks = len(current.risks)

        # 平均风险分
        trend.previous_avg_score = (
            sum(r.risk_score for r in previous.risks) / max(len(previous.risks), 1)
        )
        trend.current_avg_score = (
            sum(r.risk_score for r in current.risks) / max(len(current.risks), 1)
        )

        # 新增风险（在当前存在但上次不存在的）
        prev_names = {r.name for r in previous.risks}
        trend.new_risks = [r.name for r in current.risks if r.name not in prev_names]

        # 已缓解风险（在上次存在但当前不存在的）
        curr_names = {r.name for r in current.risks}
        trend.resolved_risks = [name for name in prev_names if name not in curr_names]

        # 趋势方向
        score_change = trend.current_avg_score - trend.previous_avg_score
        count_change = trend.current_total_risks - trend.previous_total_risks
        if score_change < -1 or count_change < -2:
            trend.trend_direction = "improving"
        elif score_change > 1 or count_change > 2:
            trend.trend_direction = "declining"
        else:
            trend.trend_direction = "stable"

        return trend

    # ────────── 风险矩阵 ──────────

    def _build_risk_matrix(self, risks: list[RiskItem]) -> RiskMatrix:
        """构建5×5风险矩阵"""
        rm = RiskMatrix(total_risks=len(risks))

        # 初始化矩阵
        matrix = {}
        for impact in range(1, 6):
            for prob in range(1, 6):
                key = f"{impact}x{prob}"
                count = sum(1 for r in risks if r.impact == impact and r.probability == prob)
                if count > 0:
                    matrix[key] = count

        rm.matrix = matrix

        # 生成可视化字符串
        rm.matrix_visual = self._visualize_matrix(matrix, len(risks))

        return rm

    def _visualize_matrix(self, matrix: dict, total: int) -> str:
        """生成5×5矩阵可视化"""
        # 影响度 5→1（从上到下），概率 1→5（从左到右）
        level_markers = {1: "·", 2: "○", 3: "●", 4: "◉", 5: "★"}
        lines = []
        lines.append("     │ P1  P2  P3  P4  P5")
        lines.append("─────┼────────────────────")

        for impact in range(5, 0, -1):
            row = f" I{impact} │"
            for prob in range(1, 6):
                key = f"{impact}x{prob}"
                count = matrix.get(key, 0)
                if count > 0:
                    marker = level_markers[min(5, count)]
                    row += f"  {count}{marker}"
                else:
                    row += "  ·"
            lines.append(row)

        lines.append("─────┴────────────────────")
        lines.append(f" 总计: {total}个风险项")

        return "\n".join(lines)

    # ────────── 工具方法 ──────────

    def _score_to_level(self, score: float) -> RiskLevel:
        """风险分数转等级"""
        if score >= 20:
            return RiskLevel.CRITICAL
        elif score >= 12:
            return RiskLevel.HIGH
        elif score >= 6:
            return RiskLevel.MEDIUM
        elif score >= 2:
            return RiskLevel.LOW
        return RiskLevel.MINIMAL

    def _build_summary(self, assessment: RiskAssessment) -> str:
        """构建风险评估摘要"""
        RISK_ZH = {"critical": "严重", "high": "高", "medium": "中", "low": "低", "minimal": "极低"}
        level_counts = {}
        for risk in assessment.risks:
            level = risk.risk_level.value
            level_zh = RISK_ZH.get(level, level)
            level_counts[level_zh] = level_counts.get(level_zh, 0) + 1

        overall_zh = RISK_ZH.get(assessment.overall_risk_level.value, assessment.overall_risk_level.value)
        parts = [f"总体风险等级: {overall_zh}"]
        if level_counts:
            level_str = ", ".join(f"{k}:{v}" for k, v in sorted(level_counts.items()))
            parts.append(f"风险分布: {level_str}")
        parts.append(f"残余风险分: {assessment.residual_risk_score}")
        parts.append(f"覆盖率: {assessment.risk_coverage:.0%}")

        if assessment.trend:
            TREND_ZH = {"improving": "改善中", "stable": "稳定", "declining": "恶化中"}
            trend_zh = TREND_ZH.get(assessment.trend.trend_direction, assessment.trend.trend_direction)
            parts.append(f"趋势: {trend_zh}")

        return "；".join(parts)
