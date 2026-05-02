"""
S10.2 - 报告组装器
==================
组装12章docx测试报告，每章内容完整填充
全部使用中文标签
"""

from dataclasses import dataclass, field
from typing import Optional, Any


@dataclass
class ReportChapter:
    """报告章节"""
    chapter_id: int
    title: str
    content: dict = field(default_factory=dict)
    charts: list = field(default_factory=list)
    tables: list = field(default_factory=list)
    sub_sections: list = field(default_factory=list)  # 子章节


# 12章报告模板
REPORT_CHAPTERS = [
    {"id": 1,  "title": "项目概览"},
    {"id": 2,  "title": "测试策略"},
    {"id": 3,  "title": "需求覆盖分析"},
    {"id": 4,  "title": "功能测试结果"},
    {"id": 5,  "title": "接口测试结果"},
    {"id": 6,  "title": "性能测试结果"},
    {"id": 7,  "title": "安全测试结果"},
    {"id": 8,  "title": "风险评估"},
    {"id": 9,  "title": "质量评估"},
    {"id": 10, "title": "发布决策"},
    {"id": 11, "title": "改进建议"},
    {"id": 12, "title": "附录"},
]

# ────────── 中文映射表 ──────────

# 项目类型中文
PROJECT_TYPE_ZH = {
    "internal": "内部项目",
    "external": "外部项目",
    "saas": "SaaS项目",
    "financial": "金融项目",
}

# 风险等级中文
RISK_LEVEL_ZH = {
    "critical": "严重",
    "high": "高",
    "medium": "中",
    "low": "低",
    "minimal": "极低",
}

# 决策结果中文
DECISION_ZH = {
    "Go": "通过发布",
    "No-Go": "拒绝发布",
    "Conditional": "条件发布",
}

# 风险偏好中文
RISK_APPETITE_ZH = {
    "conservative": "保守",
    "normal": "正常",
    "aggressive": "激进",
}

# 趋势方向中文
TREND_DIR_ZH = {
    "improving": "改善中",
    "stable": "稳定",
    "declining": "恶化中",
    "unknown": "未知",
}

# 质量维度中文
DIMENSION_ZH = {
    "functional": "功能",
    "api": "接口",
    "performance": "性能",
    "security": "安全",
    "overall": "综合",
}

# 性能指标中文
PERF_METRIC_ZH = {
    "avg_response_time": "平均响应时间(ms)",
    "avg_rt": "平均响应时间(ms)",
    "p95": "P95响应时间(ms)",
    "p99": "P99响应时间(ms)",
    "throughput": "吞吐量(次/秒)",
    "error_rate": "错误率",
    "sla_pass_rate": "SLA达标率",
    "sla_compliance": "SLA合规率",
}


class ReportAssembler:
    """
    S10.2 报告组装器
    将各阶段数据组装为完整12章测试报告
    """

    def assemble(self, data) -> list[ReportChapter]:
        """
        组装12章报告

        Args:
            data: ReportData 报告数据

        Returns:
            ReportChapter列表
        """
        chapters = []

        for chapter_def in REPORT_CHAPTERS:
            chapter = self._assemble_chapter(chapter_def, data)
            chapters.append(chapter)

        return chapters

    def _assemble_chapter(self, chapter_def: dict, data) -> ReportChapter:
        """组装单个章节"""
        chapter = ReportChapter(
            chapter_id=chapter_def["id"],
            title=chapter_def["title"],
        )

        assemblers = {
            1: self._chapter1_overview,
            2: self._chapter2_strategy,
            3: self._chapter3_coverage,
            4: self._chapter4_functional,
            5: self._chapter5_api,
            6: self._chapter6_performance,
            7: self._chapter7_security,
            8: self._chapter8_risk,
            9: self._chapter9_quality,
            10: self._chapter10_decision,
            11: self._chapter11_recommendations,
            12: self._chapter12_appendix,
        }

        assembler = assemblers.get(chapter_def["id"])
        if assembler:
            chapter = assembler(data, chapter)

        return chapter

    # ────────── 第1章：项目概览 ──────────

    def _chapter1_overview(self, data, chapter: ReportChapter) -> ReportChapter:
        project = data.project
        chapter.content = {
            "项目名称": project.name or "未指定",
            "版本号": project.version or "未指定",
            "项目类型": PROJECT_TYPE_ZH.get(project.project_type, project.project_type),
            "目标地址": project.target_url or "未指定",
            "项目描述": project.description or "无",
        }
        # 总体统计表
        agg = data.aggregated_result
        if agg:
            chapter.tables.append({
                "title": "项目测试总览",
                "headers": ["指标", "值"],
                "rows": [
                    ["总用例数", agg.overall_total],
                    ["通过数", agg.overall_passed],
                    ["失败数", agg.overall_failed],
                    ["跳过数", agg.overall_skipped],
                    ["总通过率", f"{agg.overall_pass_rate:.1%}"],
                    ["总耗时", f"{agg.total_duration_ms/1000:.1f}s"],
                ],
            })
        return chapter

    # ────────── 第2章：测试策略 ──────────

    def _chapter2_strategy(self, data, chapter: ReportChapter) -> ReportChapter:
        strategy = data.strategy
        chapter.content = {
            "测试方法": strategy.approach or "自动化测试",
            "项目类型": PROJECT_TYPE_ZH.get(
                strategy.project_type if hasattr(strategy, 'project_type') else data.project.project_type,
                getattr(strategy, 'project_type', data.project.project_type)
            ),
            "测试类型": strategy.test_types or ["功能", "接口", "性能", "安全"],
            "预估耗时": strategy.estimated_duration or "未估算",
        }
        # 权重表
        if strategy.priority_weights:
            weight_zh = {
                "functional": "功能", "api": "接口",
                "performance": "性能", "security": "安全",
            }
            chapter.tables.append({
                "title": "评估权重配置",
                "headers": ["维度", "权重"],
                "rows": [[weight_zh.get(k, k), f"{v:.0%}"] for k, v in strategy.priority_weights.items()],
            })
        return chapter

    # ────────── 第3章：需求覆盖分析 ──────────

    def _chapter3_coverage(self, data, chapter: ReportChapter) -> ReportChapter:
        scope = data.scope
        chapter.content = {
            "需求总数": scope.total_requirements,
            "已覆盖需求": scope.covered_requirements,
            "覆盖率": f"{scope.coverage_rate:.1%}" if scope.coverage_rate > 0 else "未统计",
        }
        if scope.in_scope:
            chapter.tables.append({
                "title": "范围内需求",
                "headers": ["需求"],
                "rows": [[item] for item in scope.in_scope[:20]],
            })
        if scope.out_of_scope:
            chapter.tables.append({
                "title": "范围外需求",
                "headers": ["需求"],
                "rows": [[item] for item in scope.out_of_scope[:10]],
            })
        return chapter

    # ────────── 第4章：功能测试结果 ──────────

    def _chapter4_functional(self, data, chapter: ReportChapter) -> ReportChapter:
        summary = data.functional_summary
        agg = data.aggregated_result
        func_result = getattr(agg, "functional", None) if agg else None

        chapter.content = self._domain_summary("功能", func_result, summary)

        if func_result and func_result.priority_breakdown:
            pb = func_result.priority_breakdown
            chapter.tables.append({
                "title": "优先级分布",
                "headers": ["优先级", "总数", "通过", "失败", "通过率"],
                "rows": [
                    ["P0", pb.p0_total, pb.p0_passed, pb.p0_failed, f"{pb.p0_pass_rate:.1%}"],
                    ["P1", pb.p1_total, pb.p1_passed, pb.p1_failed, f"{pb.p1_pass_rate:.1%}"],
                    ["P2", pb.p2_total, pb.p2_passed, pb.p2_failed, f"{pb.p2_pass_rate:.1%}"],
                ],
            })
        return chapter

    # ────────── 第5章：接口测试结果 ──────────

    def _chapter5_api(self, data, chapter: ReportChapter) -> ReportChapter:
        summary = data.api_summary
        agg = data.aggregated_result
        api_result = getattr(agg, "api", None) if agg else None

        chapter.content = self._domain_summary("接口", api_result, summary)

        if api_result and api_result.priority_breakdown:
            pb = api_result.priority_breakdown
            chapter.tables.append({
                "title": "接口优先级分布",
                "headers": ["优先级", "总数", "通过", "失败", "通过率"],
                "rows": [
                    ["P0", pb.p0_total, pb.p0_passed, pb.p0_failed, f"{pb.p0_pass_rate:.1%}"],
                    ["P1", pb.p1_total, pb.p1_passed, pb.p1_failed, f"{pb.p1_pass_rate:.1%}"],
                    ["P2", pb.p2_total, pb.p2_passed, pb.p2_failed, f"{pb.p2_pass_rate:.1%}"],
                ],
            })
        return chapter

    # ────────── 第6章：性能测试结果 ──────────

    def _chapter6_performance(self, data, chapter: ReportChapter) -> ReportChapter:
        summary = data.performance_summary
        agg = data.aggregated_result
        perf_result = getattr(agg, "performance", None) if agg else None

        chapter.content = self._domain_summary("性能", perf_result, summary)

        # 性能特有指标（全部中文化）
        if perf_result and perf_result.details:
            perf_details = perf_result.details
            metrics = []
            for key in ["avg_response_time", "avg_rt", "p95", "p99", "throughput", "error_rate",
                        "sla_pass_rate", "sla_compliance"]:
                if key in perf_details:
                    zh_name = PERF_METRIC_ZH.get(key, key)
                    val = perf_details[key]
                    # 格式化数值
                    if isinstance(val, float):
                        if "率" in zh_name:
                            val = f"{val:.1%}"
                        else:
                            val = f"{val:.2f}"
                    metrics.append([zh_name, str(val)])
            if metrics:
                chapter.tables.append({
                    "title": "性能指标",
                    "headers": ["指标", "值"],
                    "rows": metrics,
                })
        return chapter

    # ────────── 第7章：安全测试结果 ──────────

    def _chapter7_security(self, data, chapter: ReportChapter) -> ReportChapter:
        summary = data.security_summary
        agg = data.aggregated_result
        sec_result = getattr(agg, "security", None) if agg else None

        chapter.content = self._domain_summary("安全", sec_result, summary)

        # 安全发现详情
        findings = data.security_findings
        if findings:
            rows = []
            for f in findings[:20]:
                if isinstance(f, dict):
                    raw_level = f.get("risk_level", f.get("severity", ""))
                    rows.append([
                        f.get("name", ""),
                        RISK_LEVEL_ZH.get(str(raw_level).lower(), str(raw_level)),
                        str(f.get("risk_score", "")),
                        f.get("mitigation", "暂无"),
                    ])
            if rows:
                chapter.tables.append({
                    "title": "安全发现详情",
                    "headers": ["漏洞名称", "风险等级", "风险分", "缓解建议"],
                    "rows": rows,
                })
        return chapter

    # ────────── 第8章：风险评估 ──────────

    def _chapter8_risk(self, data, chapter: ReportChapter) -> ReportChapter:
        risk = data.risk_assessment
        if not risk:
            chapter.content = {"状态": "无风险评估数据"}
            return chapter

        chapter.content = {
            "总体风险等级": RISK_LEVEL_ZH.get(risk.overall_risk_level.value, risk.overall_risk_level.value),
            "风险项总数": len(risk.risks),
            "残余风险分": risk.residual_risk_score,
            "风险覆盖率": f"{risk.risk_coverage:.0%}",
            "summary": risk.summary,
        }

        # Top5风险表
        if risk.top_risks:
            chapter.tables.append({
                "title": "高风险项列表",
                "headers": ["风险名称", "类别", "影响度", "概率", "风险分", "等级", "缓解建议"],
                "rows": [
                    [r.name, DIMENSION_ZH.get(r.category, r.category), r.impact, r.probability,
                     r.risk_score, RISK_LEVEL_ZH.get(r.risk_level.value, r.risk_level.value),
                     r.mitigation[:50] if r.mitigation else ""]
                    for r in risk.top_risks
                ],
            })

        # 5×5风险矩阵可视化
        if risk.risk_matrix and risk.risk_matrix.matrix_visual:
            chapter.content["matrix_visual"] = risk.risk_matrix.matrix_visual

        # 趋势
        if risk.trend:
            chapter.content["trend"] = {
                "direction": TREND_DIR_ZH.get(risk.trend.trend_direction, risk.trend.trend_direction),
                "new_risks": len(risk.trend.new_risks),
                "resolved_risks": len(risk.trend.resolved_risks),
            }

        return chapter

    # ────────── 第9章：质量评估 ──────────

    def _chapter9_quality(self, data, chapter: ReportChapter) -> ReportChapter:
        quality = data.quality_score
        if not quality:
            chapter.content = {"状态": "无质量评估数据"}
            return chapter

        chapter.content = {
            "总分": quality.total_score,
            "等级": quality.grade,
            "项目类型": PROJECT_TYPE_ZH.get(quality.project_type, quality.project_type),
            "波动指数": quality.volatility_index,
            "趋势方向": TREND_DIR_ZH.get(quality.trend_direction, quality.trend_direction),
            "summary": quality.summary,
        }

        # 维度评分表
        if quality.dimensions:
            chapter.tables.append({
                "title": "四维质量评分",
                "headers": ["维度", "原始分", "权重", "加权分", "等级", "趋势变化"],
                "rows": [
                    [DIMENSION_ZH.get(d.dimension, d.dimension),
                     f"{d.raw_score:.1f}", f"{d.weight:.0%}",
                     f"{d.weighted_score:.1f}", d.grade,
                     f"{'↑' if d.trend_change > 0 else '↓' if d.trend_change < 0 else '→'}{abs(d.trend_change):.1f}"]
                    for d in quality.dimensions
                ],
            })

        # 子指标详情
        for dim in quality.dimensions:
            if dim.sub_metrics:
                dim_name = DIMENSION_ZH.get(dim.dimension, dim.dimension)
                chapter.tables.append({
                    "title": f"{dim_name}维度子指标",
                    "headers": ["指标", "分数", "权重"],
                    "rows": [[s.name, f"{s.score:.1f}", f"{s.weight:.0%}"] for s in dim.sub_metrics],
                })

        # 质量评分雷达图数据
        chapter.charts.append({
            "type": "radar",
            "title": "质量评分雷达图",
            "data": {
                "indicators": [
                    {"name": DIMENSION_ZH.get(d.dimension, d.dimension), "max": 100}
                    for d in quality.dimensions
                ],
                "values": [d.raw_score for d in quality.dimensions],
            },
        })

        return chapter

    # ────────── 第10章：发布决策 ──────────

    def _chapter10_decision(self, data, chapter: ReportChapter) -> ReportChapter:
        decision = data.release_decision
        if not decision:
            chapter.content = {"状态": "无发布决策数据"}
            return chapter

        decision_value = decision.decision.value
        chapter.content = {
            "decision": decision_value,
            "决策结果": DECISION_ZH.get(decision_value, decision_value),
            "置信度": f"{decision.confidence:.0%}",
            "数据充分性": f"{decision.data_sufficiency:.0%}",
            "风险偏好": RISK_APPETITE_ZH.get(decision.risk_appetite, str(decision.risk_appetite)),
            "决策依据": decision.reasoning,
        }

        # 规则判定表
        if decision.all_rules:
            chapter.tables.append({
                "title": "决策规则判定",
                "headers": ["规则", "名称", "条件", "判定结果", "是否触发", "详情"],
                "rows": [
                    [r.rule_id, r.name, r.condition, DECISION_ZH.get(r.result.value, r.result.value),
                     "✓" if r.is_triggered else "✗", r.details]
                    for r in decision.all_rules
                ],
            })

        # 条件发布要求
        if decision.conditions:
            chapter.tables.append({
                "title": "条件发布要求",
                "headers": ["编号", "要求", "期限", "负责人", "必须"],
                "rows": [
                    [c.requirement_id, c.description, c.deadline,
                     c.responsible, "是" if c.is_mandatory else "否"]
                    for c in decision.conditions
                ],
            })

        return chapter

    # ────────── 第11章：改进建议 ──────────

    def _chapter11_recommendations(self, data, chapter: ReportChapter) -> ReportChapter:
        recs = data.recommendations
        if not recs:
            # 从风险评估自动提取
            risk = data.risk_assessment
            if risk:
                recs = [
                    {"name": r.name, "mitigation": r.mitigation,
                     "priority": r.risk_level.value, "category": r.category}
                    for r in risk.risks
                ]

        if not recs:
            chapter.content = {"状态": "无改进建议"}
            return chapter

        # 按优先级排序
        priority_order = {"critical": 0, "high": 1, "medium": 2, "low": 3, "minimal": 4}
        sorted_recs = sorted(recs, key=lambda r: priority_order.get(
            str(r.get("priority", "medium")).lower(), 2
        ))

        chapter.content = {
            "建议总数": len(sorted_recs),
            "严重级别数": sum(1 for r in sorted_recs
                              if str(r.get("priority", "")).lower() in ("critical", "5")),
        }

        chapter.tables.append({
            "title": "改进建议清单",
            "headers": ["建议", "类别", "优先级", "缓解措施"],
            "rows": [
                [r.get("name", ""),
                 DIMENSION_ZH.get(r.get("category", ""), r.get("category", "")),
                 RISK_LEVEL_ZH.get(str(r.get("priority", "")).lower(), str(r.get("priority", ""))),
                 r.get("mitigation", r.get("suggestion", ""))[:80]]
                for r in sorted_recs[:30]
            ],
        })

        return chapter

    # ────────── 第12章：附录 ──────────

    def _chapter12_appendix(self, data, chapter: ReportChapter) -> ReportChapter:
        chapter.content = {
            "环境信息": data.environment or "无",
            "项目类型": PROJECT_TYPE_ZH.get(data.project.project_type, data.project.project_type),
        }

        # 环境信息表
        if data.environment:
            env_rows = [[k, str(v)] for k, v in data.environment.items()]
            chapter.tables.append({
                "title": "测试环境",
                "headers": ["配置项", "值"],
                "rows": env_rows,
            })

        # 审计日志
        decision = data.release_decision
        if decision and decision.audit_log:
            chapter.tables.append({
                "title": "决策审计日志",
                "headers": ["规则", "名称", "触发", "结果", "详情"],
                "rows": [
                    [e.rule_id, e.rule_name,
                     "是" if e.is_triggered else "否",
                     DECISION_ZH.get(e.result, e.result), e.details]
                    for e in decision.audit_log
                ],
            })

        return chapter

    # ────────── 工具方法 ──────────

    def _domain_summary(self, domain_name: str, domain_result, summary: dict) -> dict:
        """生成域摘要（全中文标签）"""
        if domain_result:
            return {
                "总用例数": domain_result.total,
                "通过数": domain_result.passed,
                "失败数": domain_result.failed,
                "跳过数": domain_result.skipped,
                "通过率": f"{domain_result.pass_rate:.1%}",
                "耗时(ms)": domain_result.duration_ms,
            }
        elif summary:
            return {
                "总用例数": summary.get("total", 0),
                "通过数": summary.get("passed", 0),
                "失败数": summary.get("failed", 0),
                "跳过数": summary.get("skipped", 0),
                "通过率": f"{summary.get('pass_rate', 0):.1%}" if isinstance(summary.get('pass_rate'), (int, float)) else str(summary.get('pass_rate', 'N/A')),
                "耗时(ms)": summary.get("duration_ms", 0),
            }
        return {"状态": f"无{domain_name}测试数据"}
