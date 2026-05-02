"""
S9.4 - 发布决策器
==================
9规则决策引擎：Go / No-Go / Conditional
- R1-R9 完整实现
- 条件发布具体前提条件
- 置信度计算（基于触发规则覆盖度和数据充分性）
- 决策审计日志
"""

from dataclasses import dataclass, field
from enum import Enum
from typing import Optional
import time

from .quality_evaluator import QualityScore
from .risk_assessor import RiskLevel, RiskAssessment


# ─────────────────── 数据结构 ───────────────────

class ReleaseDecision(Enum):
    GO = "Go"                   # 可以发布
    CONDITIONAL = "Conditional" # 有条件发布
    NO_GO = "No-Go"             # 不可以发布


@dataclass
class DecisionRule:
    """决策规则"""
    rule_id: str
    name: str
    condition: str          # 条件描述
    result: ReleaseDecision # 触发时的决策
    is_triggered: bool = False
    details: str = ""       # 触发详情
    severity: int = 1       # 规则严重度（1-5，影响最终决策权重）


@dataclass
class ConditionalRequirement:
    """条件发布的具体要求"""
    requirement_id: str
    description: str       # 具体要求描述
    deadline: str = ""     # 完成期限
    responsible: str = ""  # 负责人
    is_mandatory: bool = True  # 是否必须满足


@dataclass
class DecisionAuditEntry:
    """决策审计日志条目"""
    timestamp: float
    rule_id: str
    rule_name: str
    is_triggered: bool
    result: str
    details: str


@dataclass
class ReleaseDecisionResult:
    """发布决策结果"""
    decision: ReleaseDecision = ReleaseDecision.CONDITIONAL
    triggered_rules: list = field(default_factory=list)  # 触发的规则
    all_rules: list = field(default_factory=list)        # 全部规则（含未触发）
    conditions: list = field(default_factory=list)       # ConditionalRequirement列表
    reasoning: str = ""                                   # 决策理由
    confidence: float = 0.0                               # 决策置信度 0~1
    data_sufficiency: float = 0.0                         # 数据充分性 0~1
    audit_log: list = field(default_factory=list)         # DecisionAuditEntry列表
    decision_timestamp: float = 0.0
    risk_appetite: str = "normal"                         # 风险偏好：conservative/normal/aggressive


# ─────────────────── 9条决策规则定义 ───────────────────

DECISION_RULES = [
    {"id": "R1", "name": "P0用例全通过",       "condition": "functional P0 pass_rate = 100%",  "result": "Go",          "severity": 5},
    {"id": "R2", "name": "质量评分A级",         "condition": "quality_score >= 90",              "result": "Go",          "severity": 4},
    {"id": "R3", "name": "关键安全漏洞",        "condition": "security critical > 0",            "result": "No-Go",       "severity": 5},
    {"id": "R4", "name": "质量评分不及格",       "condition": "quality_score < 60",              "result": "No-Go",       "severity": 5},
    {"id": "R5", "name": "核心功能失败",         "condition": "functional pass_rate < 80%",      "result": "No-Go",       "severity": 5},
    {"id": "R6", "name": "接口通过率低",         "condition": "api pass_rate < 70%",             "result": "No-Go",       "severity": 4},
    {"id": "R7", "name": "性能不达标",          "condition": "performance SLA fail",             "result": "Conditional", "severity": 3},
    {"id": "R8", "name": "低级安全漏洞",         "condition": "security low/medium > 0",         "result": "Conditional", "severity": 2},
    {"id": "R9", "name": "质量评分B/C级",        "condition": "60 <= quality_score < 90",        "result": "Conditional", "severity": 3},
]


# ─────────────────── 风险偏好阈值 ───────────────────

RISK_APPETITE_THRESHOLDS = {
    "conservative": {  # 保守：更严格
        "quality_go": 95, "quality_no_go": 70,
        "func_pass_rate_no_go": 0.85, "api_pass_rate_no_go": 0.80,
        "sec_no_go_level": RiskLevel.HIGH,
    },
    "normal": {  # 正常
        "quality_go": 90, "quality_no_go": 60,
        "func_pass_rate_no_go": 0.80, "api_pass_rate_no_go": 0.70,
        "sec_no_go_level": RiskLevel.CRITICAL,
    },
    "aggressive": {  # 激进：更宽松
        "quality_go": 80, "quality_no_go": 50,
        "func_pass_rate_no_go": 0.70, "api_pass_rate_no_go": 0.60,
        "sec_no_go_level": RiskLevel.CRITICAL,
    },
}


# ─────────────────── 发布决策器 ───────────────────

class ReleaseDecider:
    """
    S9.4 发布决策器
    基于9条规则综合判断是否可以发布
    """

    def __init__(self, risk_appetite: str = "normal"):
        self.risk_appetite = risk_appetite
        self.thresholds = RISK_APPETITE_THRESHOLDS.get(
            risk_appetite, RISK_APPETITE_THRESHOLDS["normal"]
        )

    def decide(self, quality_score: QualityScore,
               risk_assessment: RiskAssessment,
               execution_summary: dict = None,
               aggregated_result=None) -> ReleaseDecisionResult:
        """
        执行发布决策

        Args:
            quality_score: 质量评分
            risk_assessment: 风险评估
            execution_summary: 执行摘要（含P0统计等）
            aggregated_result: 聚合结果（用于R6/R7详细判定）

        Returns:
            ReleaseDecisionResult 发布决策
        """
        result = ReleaseDecisionResult(
            decision_timestamp=time.time(),
            risk_appetite=self.risk_appetite,
        )
        audit_log = []
        rules = []

        # ── R1: P0用例全通过 ──
        r1_triggered, r1_details = self._check_p0_passed(execution_summary)
        rules.append(DecisionRule(
            rule_id="R1", name="P0用例全通过",
            condition="functional P0 pass_rate = 100%",
            result=ReleaseDecision.GO if r1_triggered else ReleaseDecision.NO_GO,
            is_triggered=r1_triggered,
            details=r1_details,
            severity=5,
        ))
        audit_log.append(DecisionAuditEntry(
            timestamp=time.time(), rule_id="R1", rule_name="P0用例全通过",
            is_triggered=r1_triggered, result="Go" if r1_triggered else "No-Go",
            details=r1_details,
        ))

        # ── R2: 质量评分A级 ──
        r2_triggered = quality_score.total_score >= self.thresholds["quality_go"]
        r2_details = f"总分{quality_score.total_score}，阈值{self.thresholds['quality_go']}"
        rules.append(DecisionRule(
            rule_id="R2", name="质量评分A级",
            condition=f"quality_score >= {self.thresholds['quality_go']}",
            result=ReleaseDecision.GO if r2_triggered else ReleaseDecision.CONDITIONAL,
            is_triggered=r2_triggered,
            details=r2_details,
            severity=4,
        ))
        audit_log.append(DecisionAuditEntry(
            timestamp=time.time(), rule_id="R2", rule_name="质量评分A级",
            is_triggered=r2_triggered, result="Go" if r2_triggered else "Conditional",
            details=r2_details,
        ))

        # ── R3: 关键安全漏洞 ──
        sec_no_go_level = self.thresholds["sec_no_go_level"]
        r3_triggered, r3_details = self._check_critical_security(
            risk_assessment, sec_no_go_level
        )
        rules.append(DecisionRule(
            rule_id="R3", name="关键安全漏洞",
            condition=f"security {sec_no_go_level.value} > 0",
            result=ReleaseDecision.NO_GO,
            is_triggered=r3_triggered,
            details=r3_details,
            severity=5,
        ))
        audit_log.append(DecisionAuditEntry(
            timestamp=time.time(), rule_id="R3", rule_name="关键安全漏洞",
            is_triggered=r3_triggered, result="No-Go" if r3_triggered else "-",
            details=r3_details,
        ))

        # ── R4: 质量评分不及格 ──
        r4_triggered = quality_score.total_score < self.thresholds["quality_no_go"]
        r4_details = f"总分{quality_score.total_score}，阈值{self.thresholds['quality_no_go']}"
        rules.append(DecisionRule(
            rule_id="R4", name="质量评分不及格",
            condition=f"quality_score < {self.thresholds['quality_no_go']}",
            result=ReleaseDecision.NO_GO,
            is_triggered=r4_triggered,
            details=r4_details,
            severity=5,
        ))
        audit_log.append(DecisionAuditEntry(
            timestamp=time.time(), rule_id="R4", rule_name="质量评分不及格",
            is_triggered=r4_triggered, result="No-Go" if r4_triggered else "-",
            details=r4_details,
        ))

        # ── R5: 核心功能失败 ──
        func_dim = next((d for d in quality_score.dimensions if d.dimension == "functional"), None)
        func_pass_rate = func_dim.raw_score / 100 if func_dim else 0
        r5_triggered = func_pass_rate < self.thresholds["func_pass_rate_no_go"]
        r5_details = f"功能通过率{func_pass_rate:.1%}，阈值{self.thresholds['func_pass_rate_no_go']:.1%}"
        rules.append(DecisionRule(
            rule_id="R5", name="核心功能失败",
            condition=f"functional pass_rate < {self.thresholds['func_pass_rate_no_go']:.0%}",
            result=ReleaseDecision.NO_GO,
            is_triggered=r5_triggered,
            details=r5_details,
            severity=5,
        ))
        audit_log.append(DecisionAuditEntry(
            timestamp=time.time(), rule_id="R5", rule_name="核心功能失败",
            is_triggered=r5_triggered, result="No-Go" if r5_triggered else "-",
            details=r5_details,
        ))

        # ── R6: 接口通过率低 ──
        api_dim = next((d for d in quality_score.dimensions if d.dimension == "api"), None)
        api_pass_rate = api_dim.raw_score / 100 if api_dim else 0
        r6_triggered = api_pass_rate < self.thresholds["api_pass_rate_no_go"]
        r6_details = f"接口通过率{api_pass_rate:.1%}，阈值{self.thresholds['api_pass_rate_no_go']:.1%}"
        rules.append(DecisionRule(
            rule_id="R6", name="接口通过率低",
            condition=f"api pass_rate < {self.thresholds['api_pass_rate_no_go']:.0%}",
            result=ReleaseDecision.NO_GO,
            is_triggered=r6_triggered,
            details=r6_details,
            severity=4,
        ))
        audit_log.append(DecisionAuditEntry(
            timestamp=time.time(), rule_id="R6", rule_name="接口通过率低",
            is_triggered=r6_triggered, result="No-Go" if r6_triggered else "-",
            details=r6_details,
        ))

        # ── R7: 性能不达标 ──
        r7_triggered, r7_details = self._check_performance(aggregated_result, quality_score)
        rules.append(DecisionRule(
            rule_id="R7", name="性能不达标",
            condition="performance SLA fail",
            result=ReleaseDecision.CONDITIONAL,
            is_triggered=r7_triggered,
            details=r7_details,
            severity=3,
        ))
        audit_log.append(DecisionAuditEntry(
            timestamp=time.time(), rule_id="R7", rule_name="性能不达标",
            is_triggered=r7_triggered, result="Conditional" if r7_triggered else "-",
            details=r7_details,
        ))

        # ── R8: 低级安全漏洞 ──
        r8_triggered, r8_details = self._check_low_security(risk_assessment)
        rules.append(DecisionRule(
            rule_id="R8", name="低级安全漏洞",
            condition="security low/medium > 0",
            result=ReleaseDecision.CONDITIONAL,
            is_triggered=r8_triggered,
            details=r8_details,
            severity=2,
        ))
        audit_log.append(DecisionAuditEntry(
            timestamp=time.time(), rule_id="R8", rule_name="低级安全漏洞",
            is_triggered=r8_triggered, result="Conditional" if r8_triggered else "-",
            details=r8_details,
        ))

        # ── R9: 质量评分B/C级 ──
        r9_triggered = (self.thresholds["quality_no_go"]
                        <= quality_score.total_score
                        < self.thresholds["quality_go"])
        r9_details = f"总分{quality_score.total_score}，在[{self.thresholds['quality_no_go']},{self.thresholds['quality_go']})区间"
        rules.append(DecisionRule(
            rule_id="R9", name="质量评分B/C级",
            condition=f"{self.thresholds['quality_no_go']} <= quality_score < {self.thresholds['quality_go']}",
            result=ReleaseDecision.CONDITIONAL,
            is_triggered=r9_triggered,
            details=r9_details,
            severity=3,
        ))
        audit_log.append(DecisionAuditEntry(
            timestamp=time.time(), rule_id="R9", rule_name="质量评分B/C级",
            is_triggered=r9_triggered, result="Conditional" if r9_triggered else "-",
            details=r9_details,
        ))

        # ── 综合决策 ──
        no_go_rules = [r for r in rules if r.is_triggered and r.result == ReleaseDecision.NO_GO]
        go_rules = [r for r in rules if r.is_triggered and r.result == ReleaseDecision.GO]
        conditional_rules = [r for r in rules if r.is_triggered and r.result == ReleaseDecision.CONDITIONAL]

        if no_go_rules:
            result.decision = ReleaseDecision.NO_GO
            result.triggered_rules = no_go_rules
        elif conditional_rules:
            result.decision = ReleaseDecision.CONDITIONAL
            result.triggered_rules = conditional_rules
            result.conditions = self._generate_conditions(conditional_rules, quality_score, risk_assessment)
        else:
            result.decision = ReleaseDecision.GO
            result.triggered_rules = go_rules

        # 全部规则
        result.all_rules = rules

        # 置信度计算
        result.confidence = self._calc_confidence(rules, execution_summary, aggregated_result)
        result.data_sufficiency = self._calc_data_sufficiency(execution_summary, aggregated_result)

        # 决策理由
        result.reasoning = self._build_reasoning(result, rules)
        result.audit_log = audit_log

        return result

    # ────────── 规则检查 ──────────

    def _check_p0_passed(self, execution_summary: dict) -> tuple[bool, str]:
        """R1: 检查P0用例是否全通过"""
        if not execution_summary:
            return False, "无执行摘要数据"
        p0_total = execution_summary.get("p0_total", 0)
        p0_passed = execution_summary.get("p0_passed", 0)
        if p0_total == 0:
            return False, "无P0用例数据"
        passed = p0_passed == p0_total
        return passed, f"P0: {p0_passed}/{p0_total}通过"

    def _check_critical_security(self, risk_assessment: RiskAssessment,
                                  no_go_level: RiskLevel) -> tuple[bool, str]:
        """R3: 检查关键安全漏洞"""
        sec_risks = [r for r in risk_assessment.risks if r.category == "security"]
        critical_count = 0
        level_order = {
            RiskLevel.MINIMAL: 1, RiskLevel.LOW: 2, RiskLevel.MEDIUM: 3,
            RiskLevel.HIGH: 4, RiskLevel.CRITICAL: 5,
        }
        no_go_order = level_order.get(no_go_level, 5)
        for risk in sec_risks:
            if level_order.get(risk.risk_level, 0) >= no_go_order:
                critical_count += 1

        if critical_count > 0:
            return True, f"发现{critical_count}个{no_go_level.value}+级安全漏洞"
        return False, f"无{no_go_level.value}+级安全漏洞"

    def _check_performance(self, aggregated_result, quality_score) -> tuple[bool, str]:
        """R7: 检查性能是否达标"""
        perf_dim = next((d for d in quality_score.dimensions
                          if d.dimension == "performance"), None)
        if not perf_dim:
            return False, "无性能测试数据"

        # 性能原始分 < 80 视为不达标
        if perf_dim.raw_score < 80:
            return True, f"性能评分{perf_dim.raw_score:.0f}，低于80分阈值"

        # 检查SLA达标率（从details提取）
        if aggregated_result:
            perf_result = getattr(aggregated_result, "performance", None)
            if perf_result and perf_result.details:
                sla_rate = perf_result.details.get("sla_pass_rate", None)
                if sla_rate is not None and sla_rate < 1.0:
                    return True, f"SLA达标率{sla_rate:.1%}，未100%达标"

        return False, f"性能评分{perf_dim.raw_score:.0f}，达标"

    def _check_low_security(self, risk_assessment: RiskAssessment) -> tuple[bool, str]:
        """R8: 检查低级安全漏洞"""
        low_medium_risks = [
            r for r in risk_assessment.risks
            if r.category == "security" and r.risk_level in (RiskLevel.LOW, RiskLevel.MEDIUM)
        ]
        if low_medium_risks:
            return True, f"发现{len(low_medium_risks)}个低/中级安全漏洞"
        return False, "无低/中级安全漏洞"

    # ────────── 条件发布要求 ──────────

    def _generate_conditions(self, conditional_rules: list[DecisionRule],
                              quality_score: QualityScore,
                              risk_assessment: RiskAssessment) -> list[ConditionalRequirement]:
        """生成条件发布的具体要求"""
        conditions = []

        for rule in conditional_rules:
            if rule.rule_id == "R7":
                conditions.append(ConditionalRequirement(
                    requirement_id="CR1",
                    description="性能问题需在发布后48小时内优化完成",
                    deadline="发布后48小时",
                    responsible="性能团队",
                    is_mandatory=True,
                ))
            elif rule.rule_id == "R8":
                conditions.append(ConditionalRequirement(
                    requirement_id="CR2",
                    description="低/中级安全漏洞需在下个迭代修复",
                    deadline="下个迭代结束前",
                    responsible="安全团队",
                    is_mandatory=False,
                ))
            elif rule.rule_id == "R9":
                conditions.append(ConditionalRequirement(
                    requirement_id="CR3",
                    description=f"质量评分需提升至{self.thresholds['quality_go']}分以上，"
                               f"当前{quality_score.total_score:.0f}分",
                    deadline="下个迭代结束前",
                    responsible="测试团队",
                    is_mandatory=True,
                ))

        # 如果没有匹配到特定规则，生成通用条件
        if not conditions:
            for rule in conditional_rules:
                conditions.append(ConditionalRequirement(
                    requirement_id=f"CR_{rule.rule_id}",
                    description=f"需满足规则{rule.rule_id}({rule.name})的条件",
                    deadline="下个迭代结束前",
                    is_mandatory=True,
                ))

        return conditions

    # ────────── 置信度计算 ──────────

    def _calc_confidence(self, rules: list[DecisionRule],
                          execution_summary: dict,
                          aggregated_result) -> float:
        """
        决策置信度计算
        基于三个因子：
        1. 规则覆盖度（触发的规则数/总规则数）40%
        2. 数据一致性（各规则判定是否一致）30%
        3. 数据充分性（有执行摘要/聚合结果）30%
        """
        # 因子1: 规则覆盖度
        triggered_count = sum(1 for r in rules if r.is_triggered)
        coverage = triggered_count / max(len(rules), 1)

        # 因子2: 数据一致性（触发的规则指向同一决策方向）
        if triggered_count > 0:
            results = [r.result for r in rules if r.is_triggered]
            most_common = max(set(results), key=results.count)
            consistency = results.count(most_common) / len(results)
        else:
            consistency = 0.5  # 无触发时中等置信度

        # 因子3: 数据充分性
        sufficiency = 0.0
        if execution_summary:
            sufficiency += 0.15
            if execution_summary.get("p0_total", 0) > 0:
                sufficiency += 0.1
        if aggregated_result:
            sufficiency += 0.15
            domains = [getattr(aggregated_result, d, None)
                      for d in ["functional", "api", "performance", "security"]]
            sufficiency += 0.1 * sum(1 for d in domains if d and d.total > 0) / 4

        confidence = coverage * 0.4 + consistency * 0.3 + sufficiency * 0.3
        return round(min(1.0, confidence), 4)

    def _calc_data_sufficiency(self, execution_summary: dict,
                                aggregated_result) -> float:
        """数据充分性评估"""
        score = 0.0

        # 有执行摘要
        if execution_summary:
            score += 0.2
            if "p0_total" in execution_summary:
                score += 0.1
            if len(execution_summary) >= 3:
                score += 0.1

        # 有聚合结果
        if aggregated_result:
            score += 0.2
            for domain in ["functional", "api", "performance", "security"]:
                d = getattr(aggregated_result, domain, None)
                if d and d.total > 0:
                    score += 0.1

        return round(min(1.0, score), 4)

    # ────────── 决策理由 ──────────

    def _build_reasoning(self, result: ReleaseDecisionResult,
                          rules: list[DecisionRule]) -> str:
        """构建决策理由"""
        DECISION_ZH = {"Go": "通过发布", "No-Go": "拒绝发布", "Conditional": "条件发布"}
        decision_zh = DECISION_ZH.get(result.decision.value, result.decision.value)
        parts = [f"决策: {decision_zh}"]

        # 触发的规则
        triggered = [r for r in rules if r.is_triggered]
        if triggered:
            parts.append(f"触发规则: {', '.join(r.rule_id for r in triggered)}")

        # 未触发的规则
        not_triggered = [r for r in rules if not r.is_triggered]
        if not_triggered:
            parts.append(f"未触发: {', '.join(r.rule_id for r in not_triggered)}")

        # 置信度
        parts.append(f"置信度: {result.confidence:.0%}")
        parts.append(f"数据充分性: {result.data_sufficiency:.0%}")

        # 条件发布要求
        if result.conditions:
            cond_str = "; ".join(
                f"{c.requirement_id}: {c.description}" for c in result.conditions
            )
            parts.append(f"前提条件: {cond_str}")

        return " | ".join(parts)
