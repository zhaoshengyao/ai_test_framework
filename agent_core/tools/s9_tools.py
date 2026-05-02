"""
S9 - 评估决策工具集
==================
将 S9 阶段的 4 个模块封装为 BaseTool 子类

工具列表：
- aggregate_results: 聚合各域执行结果
- evaluate_quality: 四维加权质量评估
- assess_risk: 风险评估（5×5 矩阵）
- decide_release: 发布决策（9 规则）
"""

from typing import Any, Optional, Union

from .base import BaseTool, ToolResult


def _import_s9():
    from skills.s9_evaluation import (
        ResultAggregator, QualityEvaluator, RiskAssessor, ReleaseDecider,
        AggregatedResult, DomainResult, PriorityBreakdown, DefectDensity,
        QualityScore, RiskAssessment,
    )
    return (ResultAggregator, QualityEvaluator, RiskAssessor, ReleaseDecider,
            AggregatedResult, DomainResult, PriorityBreakdown, DefectDensity,
            QualityScore, RiskAssessment)


def _dict_to_domain_result(d: dict, domain: str = "") -> 'DomainResult':
    """将 dict 转换为 DomainResult dataclass（LLM 参数格式适配）"""
    AggregatedResult, _, _, _, _, DomainResult, PriorityBreakdown, DefectDensity, _, _ = _import_s9()
    if not d or not isinstance(d, dict):
        return DomainResult(domain=domain)

    pb = None
    pb_data = d.get("priority_breakdown", d.get("by_priority"))
    if pb_data and isinstance(pb_data, dict):
        pb = PriorityBreakdown(
            p0_total=pb_data.get("p0_total", pb_data.get("total", 0)),
            p0_passed=pb_data.get("p0_passed", pb_data.get("passed", 0)),
            p0_failed=pb_data.get("p0_failed", pb_data.get("failed", 0)),
            p0_pass_rate=pb_data.get("p0_pass_rate", 0.0),
            p1_total=pb_data.get("p1_total", 0),
            p1_passed=pb_data.get("p1_passed", 0),
            p1_failed=pb_data.get("p1_failed", 0),
            p1_pass_rate=pb_data.get("p1_pass_rate", 0.0),
            p2_total=pb_data.get("p2_total", 0),
            p2_passed=pb_data.get("p2_passed", 0),
            p2_failed=pb_data.get("p2_failed", 0),
            p2_pass_rate=pb_data.get("p2_pass_rate", 0.0),
        )

    dd = None
    dd_data = d.get("defect_density", d.get("defects"))
    if dd_data:
        if isinstance(dd_data, dict):
            dd = DefectDensity(
                total_defects=dd_data.get("total_defects", dd_data.get("count", 0)),
                total_test_points=dd_data.get("total_test_points", dd_data.get("points", 0)),
                density=dd_data.get("density", 0.0),
            )
        elif isinstance(dd_data, (int, float)):
            dd = DefectDensity(total_defects=int(dd_data))

    total = d.get("total", d.get("total_cases", 0))
    passed = d.get("passed", d.get("pass", d.get("success", 0)))
    failed = d.get("failed", d.get("fail", d.get("failure", 0)))
    skipped = d.get("skipped", d.get("skip", 0))
    error = d.get("error", d.get("errors", 0))
    pass_rate = round(passed / max(total, 1), 4) if total > 0 else 0.0

    return DomainResult(
        domain=domain,
        total=total, passed=passed, failed=failed,
        skipped=skipped, error=error,
        pass_rate=pass_rate,
        duration_ms=d.get("duration_ms", d.get("duration", 0)),
        details=d,
        priority_breakdown=pb,
        defect_density=dd,
    )


def _dict_to_aggregated(d: Union[dict, Any]) -> 'AggregatedResult':
    """将 dict 转换为 AggregatedResult dataclass（LLM 参数格式适配）"""
    # 先获取类型，避免函数体内重新赋值导致 UnboundLocalError
    (ResultAggregator_, QualityEvaluator_, RiskAssessor_, ReleaseDecider_,
     AggregatedResult_, DomainResult_, PriorityBreakdown_, DefectDensity_,
     QualityScore_, RiskAssessment_) = _import_s9()
    
    if isinstance(d, AggregatedResult_):
        return d
    if not isinstance(d, dict):
        return AggregatedResult_()

    result = AggregatedResult_(
        overall_total=d.get("overall_total", d.get("total_cases", 0)),
        overall_passed=d.get("overall_passed", 0),
        overall_failed=d.get("overall_failed", d.get("total_defects", 0)),
        overall_pass_rate=d.get("overall_pass_rate", 0.0),
        anomalies=[],
    )
    for domain in ["functional", "api", "performance", "security"]:
        domain_data = d.get(domain)
        if domain_data:
            setattr(result, domain, _dict_to_domain_result(domain_data, domain))
    return result


def _dict_to_quality_score(d: Union[dict, Any]) -> 'QualityScore':
    """将 dict 转换为 QualityScore dataclass（LLM 参数格式适配）"""
    (_, _, _, _, _, _, _, _, QualityScore_, _) = _import_s9()
    if isinstance(d, QualityScore_):
        return d
    if not isinstance(d, dict):
        return QualityScore_()

    return QualityScore_(
        total_score=d.get("total_score", d.get("overall", d.get("overall_score", 0.0))),
        grade=d.get("grade", "N/A"),
        dimensions=[],
        summary=d.get("summary", ""),
    )


def _dict_to_risk_assessment(d: Union[dict, Any]) -> 'RiskAssessment':
    """将 dict 转换为 RiskAssessment dataclass（LLM 参数格式适配）"""
    # 先拿到类型，避免函数体内重新赋值引发 UnboundLocalError
    (_, _, _, _, _, _, _, _, _, RiskAssessment_) = _import_s9()
    if isinstance(d, RiskAssessment_):
        return d
    if not isinstance(d, dict):
        return RiskAssessment_()

    # 解析 overall_risk_level（可能是字符串或枚举）
    from skills.s9_evaluation.risk_assessor import RiskLevel
    raw_level = d.get("overall_risk_level", d.get("risk_level", "medium"))
    if isinstance(raw_level, RiskLevel):
        overall_level = raw_level
    else:
        level_map = {
            "minimal": RiskLevel.MINIMAL,
            "low": RiskLevel.LOW,
            "medium": RiskLevel.MEDIUM,
            "high": RiskLevel.HIGH,
            "critical": RiskLevel.CRITICAL,
        }
        overall_level = level_map.get(str(raw_level).lower(), RiskLevel.MEDIUM)

    return RiskAssessment_(
        risks=d.get("risks", d.get("risk_items", [])),
        overall_risk_level=overall_level,
        top_risks=d.get("top_risks", []),
        residual_risk_score=d.get("residual_risk_score", d.get("residual_risk", 0.0)),
        risk_coverage=d.get("risk_coverage", 0.0),
        summary=d.get("summary", ""),
    )


class AggregateResultsTool(BaseTool):
    """聚合各域执行结果"""
    
    name = "s9_aggregate_results"
    description = "聚合 S5-S8 各域执行结果，进行优先级拆分、缺陷密度计算、历史趋势对比和异常检测"
    parameters = {
        "type": "object",
        "properties": {
            "execution_summaries": {
                "type": "object",
                "description": "各域执行摘要，如 {\"ui\": {...}, \"api\": {...}, \"perf\": {...}, \"security\": {...}}"
            },
            "previous_result": {
                "type": "object",
                "description": "上次聚合结果（用于趋势对比）"
            },
            "build_id": {
                "type": "string",
                "description": "构建版本号"
            }
        },
        "required": ["execution_summaries"]
    }
    
    def execute(self, **kwargs) -> ToolResult:
        try:
            ResultAggregator, *_ = _import_s9()
            aggregator = ResultAggregator()
            
            result = aggregator.aggregate(
                execution_summaries=kwargs.get("execution_summaries", {}),
                previous_result=kwargs.get("previous_result"),
                build_id=kwargs.get("build_id", ""),
            )
            
            total_cases = result.total_cases if hasattr(result, 'total_cases') else 0
            total_defects = result.total_defects if hasattr(result, 'total_defects') else 0
            
            return ToolResult(
                success=True,
                data={"total_cases": total_cases, "total_defects": total_defects},
                summary=f"结果聚合完成: {total_cases} 用例, {total_defects} 缺陷"
            )
        except Exception as e:
            return ToolResult(success=False, error=f"结果聚合失败: {e}")


class EvaluateQualityTool(BaseTool):
    """四维加权质量评估"""
    
    name = "s9_evaluate_quality"
    description = "执行四维加权质量评估（功能/API/性能/安全），包括维度内子指标拆分、趋势环比和波动检测"
    parameters = {
        "type": "object",
        "properties": {
            "aggregated_result": {
                "type": "object",
                "description": "聚合结果（由 s9_aggregate_results 产出）"
            },
            "weights": {
                "type": "object",
                "description": "自定义权重配置，如 {\"functional\": 0.55, \"api\": 0.25, \"performance\": 0.1, \"security\": 0.1}"
            },
            "previous_score": {
                "type": "object",
                "description": "上次质量评分（用于趋势对比）"
            }
        },
        "required": ["aggregated_result"]
    }
    
    def execute(self, **kwargs) -> ToolResult:
        try:
            _, QualityEvaluator, *_ = _import_s9()
            evaluator = QualityEvaluator()
            
            # LLM 参数格式适配：dict → AggregatedResult dataclass
            aggregated = kwargs.get("aggregated_result")
            if isinstance(aggregated, dict):
                aggregated = _dict_to_aggregated(aggregated)
            
            result = evaluator.evaluate(
                aggregated=aggregated,
                weights=kwargs.get("weights"),
                previous_score=kwargs.get("previous_score"),
            )
            
            # 修复：QualityScore 用 total_score 而非 overall
            overall = result.total_score if hasattr(result, 'total_score') else 0
            grade = result.grade if hasattr(result, 'grade') else "N/A"
            
            # 维度分：DimensionScore 用 dimension 而非 name，raw_score 而非 score
            dimensions = {}
            if hasattr(result, 'dimensions'):
                for d in result.dimensions:
                    dim_name = d.dimension if hasattr(d, 'dimension') else (d.name if hasattr(d, 'name') else str(d))
                    dim_score = d.raw_score if hasattr(d, 'raw_score') else (d.score if hasattr(d, 'score') else 0)
                    dimensions[dim_name] = dim_score
            
            return ToolResult(
                success=True,
                data={"overall_score": overall, "grade": grade, "dimensions": dimensions},
                summary=f"质量评估完成: 综合评分 {overall}（{grade}），维度: {dimensions}"
            )
        except Exception as e:
            return ToolResult(success=False, error=f"质量评估失败: {e}")


class AssessRiskTool(BaseTool):
    """风险评估"""
    
    name = "s9_assess_risk"
    description = "基于 5×5 概率×影响矩阵评估风险，量化残余风险，支持趋势追踪和缓解建议"
    parameters = {
        "type": "object",
        "properties": {
            "aggregated_result": {
                "type": "object",
                "description": "聚合结果（由 s9_aggregate_results 产出）"
            },
            "quality_score": {
                "type": "object",
                "description": "质量评分（由 s9_evaluate_quality 产出）"
            },
            "security_findings": {
                "type": "array",
                "description": "安全发现列表"
            },
            "previous_assessment": {
                "type": "object",
                "description": "上次风险评估（用于趋势追踪）"
            }
        },
        "required": ["aggregated_result", "quality_score"]
    }
    
    def execute(self, **kwargs) -> ToolResult:
        try:
            _, _, RiskAssessor, *_ = _import_s9()
            assessor = RiskAssessor()
            
            # LLM 参数格式适配：dict → dataclass
            aggregated_result = kwargs.get("aggregated_result")
            if isinstance(aggregated_result, dict):
                aggregated_result = _dict_to_aggregated(aggregated_result)
            
            quality_score = kwargs.get("quality_score")
            if isinstance(quality_score, dict):
                quality_score = _dict_to_quality_score(quality_score)
            
            result = assessor.assess(
                aggregated_result=aggregated_result,
                quality_score=quality_score,
                security_findings=kwargs.get("security_findings"),
                previous_assessment=kwargs.get("previous_assessment"),
            )
            
            # 修复：RiskAssessment 用 overall_risk_level 而非 risk_level
            risk_level = result.overall_risk_level if hasattr(result, 'overall_risk_level') else (
                result.risk_level if hasattr(result, 'risk_level') else "medium")
            residual = result.residual_risk_score if hasattr(result, 'residual_risk_score') else (
                result.residual_risk if hasattr(result, 'residual_risk') else 0)
            risk_count = len(result.risks) if hasattr(result, 'risks') else (
                len(result.risk_items) if hasattr(result, 'risk_items') else 0)
            
            return ToolResult(
                success=True,
                data={"risk_level": str(risk_level.value if hasattr(risk_level, 'value') else risk_level),
                      "residual_risk": residual, "risk_item_count": risk_count},
                summary=f"风险评估完成: 等级 {risk_level}，残余风险 {residual}，{risk_count} 个风险项"
            )
        except Exception as e:
            return ToolResult(success=False, error=f"风险评估失败: {e}")


class DecideReleaseTool(BaseTool):
    """发布决策"""
    
    name = "s9_decide_release"
    description = "基于 9 条规则和风险偏好进行发布决策（Go/No-Go/Conditional），生成条件发布要求和审计日志"
    parameters = {
        "type": "object",
        "properties": {
            "quality_score": {
                "type": "object",
                "description": "质量评分（由 s9_evaluate_quality 产出）"
            },
            "risk_assessment": {
                "type": "object",
                "description": "风险评估（由 s9_assess_risk 产出）"
            },
            "execution_summary": {
                "type": "object",
                "description": "执行摘要"
            },
            "risk_appetite": {
                "type": "string",
                "description": "风险偏好: conservative/moderate/aggressive",
                "enum": ["conservative", "moderate", "aggressive"]
            }
        },
        "required": ["quality_score", "risk_assessment"]
    }
    
    def execute(self, **kwargs) -> ToolResult:
        try:
            _, _, _, ReleaseDecider, *_ = _import_s9()
            decider = ReleaseDecider()
            
            # LLM 参数格式适配：dict → dataclass
            quality_score = kwargs.get("quality_score")
            if isinstance(quality_score, dict):
                quality_score = _dict_to_quality_score(quality_score)

            risk_assessment = kwargs.get("risk_assessment")
            if isinstance(risk_assessment, dict):
                risk_assessment = _dict_to_risk_assessment(risk_assessment)

            result = decider.decide(
                quality_score=quality_score,
                risk_assessment=risk_assessment,
                execution_summary=kwargs.get("execution_summary"),
            )
            
            decision = result.decision if hasattr(result, 'decision') else "conditional"
            confidence = result.confidence if hasattr(result, 'confidence') else 0.5
            conditions = len(result.conditions) if hasattr(result, 'conditions') else 0
            
            decision_zh = {"go": "发布 ✅", "no_go": "不发布 ❌", "conditional": "条件发布 ⚠️"}.get(str(decision).lower(), str(decision))
            
            return ToolResult(
                success=True,
                data={"decision": str(decision), "decision_label": decision_zh,
                      "confidence": confidence, "conditions_count": conditions},
                summary=f"发布决策: {decision_zh}，置信度 {confidence:.2f}"
            )
        except Exception as e:
            return ToolResult(success=False, error=f"发布决策失败: {e}")


def get_s9_tools() -> list[BaseTool]:
    """获取 S9 阶段所有工具实例"""
    return [
        AggregateResultsTool(),
        EvaluateQualityTool(),
        AssessRiskTool(),
        DecideReleaseTool(),
    ]
