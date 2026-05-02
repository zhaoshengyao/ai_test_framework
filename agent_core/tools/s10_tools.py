"""
S10 - 报告生成工具集
====================
将 S10 阶段的 5 个模块封装为 BaseTool 子类

工具列表：
- assemble_report: 组装 12 章测试报告
- generate_docx: 生成 Word 报告
- generate_html: 生成 HTML 报告
- generate_dashboard: 生成 ECharts Dashboard
- save_knowledge: 保存测试经验知识
"""

from typing import Any, Optional
import time
from pathlib import Path

from .base import BaseTool, ToolResult


def _get_project_name() -> str:
    """获取项目名称：优先从 shared 配置获取，否则返回空"""
    try:
        from shared import get_project_name
        return get_project_name()
    except Exception:
        return ""


def _resolve_output_path(raw_path: str, suffix: str) -> str:
    """
    归一化输出路径：强制写入 run_dir/reports/

    Args:
        raw_path: LLM 传入的 output_path（可能是相对路径、绝对路径、或非法值）
        suffix: 文件后缀（如 "测试报告.docx"）

    Returns:
        归一化后的绝对路径（run_dir/reports/{project_name}_{suffix}）
    """
    from shared import get_run_dir, get_project_name
    _run = get_run_dir()
    project_name = get_project_name() or "测试报告"

    if not _run:
        # 降级：无法获取 run_dir 时使用项目根/output/reports/
        return ""

    # 如果 LLM 传了路径但不是绝对路径 → 忽略，强制用 run_dir
    if raw_path and Path(raw_path).is_absolute():
        return raw_path

    # 统一使用 run_dir/reports/{project_name}_{suffix}
    return str(_run / "reports" / f"{project_name}_{suffix}")


def _import_s10():
    from skills.s10_report import (
        DataLoader, ReportAssembler, TemplateEngine, DashboardGenerator, KnowledgeStore,
    )
    return DataLoader, ReportAssembler, TemplateEngine, DashboardGenerator, KnowledgeStore


def _dict_to_risk_assessment(d):
    """将 dict 转换为 RiskAssessment dataclass（LLM 参数格式适配）"""
    if d is None:
        return None
    from skills.s9_evaluation.risk_assessor import RiskLevel
    from skills.s9_evaluation import RiskAssessment

    if isinstance(d, RiskAssessment):
        return d
    if not isinstance(d, dict):
        return None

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

    return RiskAssessment(
        risks=d.get("risks", d.get("risk_items", [])),
        overall_risk_level=overall_level,
        top_risks=d.get("top_risks", []),
        residual_risk_score=d.get("residual_risk_score", d.get("residual_risk", 0.0)),
        risk_coverage=d.get("risk_coverage", 0.0),
        summary=d.get("summary", ""),
    )


def _dict_to_quality_score(d):
    """将 dict 转换为 QualityScore dataclass"""
    if d is None:
        return None
    from skills.s9_evaluation import QualityScore
    if isinstance(d, QualityScore):
        return d
    if not isinstance(d, dict):
        return None
    return QualityScore(
        total_score=d.get("total_score", d.get("overall", d.get("overall_score", 0.0))),
        grade=d.get("grade", "N/A"),
        dimensions=[],
        summary=d.get("summary", ""),
    )


def _dict_to_release_decision(d):
    """将 dict 转换为 ReleaseDecisionResult dataclass（LLM 参数格式适配）"""
    if d is None:
        return None
    from skills.s9_evaluation.release_decider import ReleaseDecision, ReleaseDecisionResult
    if isinstance(d, ReleaseDecisionResult):
        return d
    if not isinstance(d, dict):
        return None

    # 转换 decision 枚举
    raw_decision = d.get("decision", "Conditional")
    if isinstance(raw_decision, ReleaseDecision):
        decision = raw_decision
    else:
        decision_map = {
            "go": ReleaseDecision.GO,
            "conditional": ReleaseDecision.CONDITIONAL,
            "no-go": ReleaseDecision.NO_GO,
            "no_go": ReleaseDecision.NO_GO,
            "nogo": ReleaseDecision.NO_GO,
        }
        decision = decision_map.get(str(raw_decision).lower().replace(" ", "-"), ReleaseDecision.CONDITIONAL)

    return ReleaseDecisionResult(
        decision=decision,
        triggered_rules=d.get("triggered_rules", []),
        all_rules=d.get("all_rules", []),
        conditions=d.get("conditions", []),
        reasoning=d.get("reasoning", ""),
        confidence=d.get("confidence", 0.0),
        data_sufficiency=d.get("data_sufficiency", 0.0),
        audit_log=d.get("audit_log", []),
        decision_timestamp=d.get("decision_timestamp", 0.0),
        risk_appetite=d.get("risk_appetite", "normal"),
    )


def _dict_to_chapter(d):
    """将 dict 或 str 转换为 ReportChapter dataclass"""
    from skills.s10_report.report_assembler import ReportChapter
    if isinstance(d, ReportChapter):
        return d
    # LLM 可能直接传字符串标题作为 chapter
    if isinstance(d, str):
        return ReportChapter(chapter_id=0, title=d, content={})
    if not isinstance(d, dict):
        return None
    # LLM 可能传 content 为字符串，统一包装为 dict
    _content = d.get("content", {})
    if isinstance(_content, str):
        _content = {"text": _content}
    return ReportChapter(
        chapter_id=int(d.get("chapter_id", d.get("id", 0))),
        title=d.get("title", ""),
        content=_content,
        charts=d.get("charts", []),
        tables=d.get("tables", []),
        sub_sections=d.get("sub_sections", []),
    )


def _chapter_to_dict(chapter) -> dict:
    """将 ReportChapter dataclass 序列化为 dict（供 LLM 使用）"""
    from dataclasses import asdict
    if hasattr(chapter, '__dataclass_fields__'):
        return asdict(chapter)
    if isinstance(chapter, dict):
        return chapter
    return {"title": str(chapter), "content": {}}


def _normalize_chapters(chapters):
    """确保 chapters 列表中每个元素都是 ReportChapter dataclass"""
    if not chapters:
        return []
    result = []
    for ch in chapters:
        normalized = _dict_to_chapter(ch)
        if normalized is not None:
            result.append(normalized)
    return result


def _normalize_report_data(raw_data):
    """将 LLM 传来的 dict 转换为 ReportData dataclass，并对嵌套的 S9 字段做 dict→dataclass 转换"""
    if raw_data is None:
        return None
    from skills.s10_report.data_loader import ReportData, DataLoader
    if isinstance(raw_data, ReportData):
        # 已经是 dataclass，但仍需检查嵌套字段
        pass
    elif isinstance(raw_data, dict):
        loader = DataLoader()
        raw_data = loader.load_from_dict(raw_data)
    else:
        return raw_data

    if isinstance(raw_data, ReportData):
        if isinstance(raw_data.risk_assessment, dict):
            raw_data.risk_assessment = _dict_to_risk_assessment(raw_data.risk_assessment)
        if isinstance(raw_data.quality_score, dict):
            raw_data.quality_score = _dict_to_quality_score(raw_data.quality_score)
        if isinstance(raw_data.aggregated_result, dict):
            from agent_core.tools.s9_tools import _dict_to_aggregated
            raw_data.aggregated_result = _dict_to_aggregated(raw_data.aggregated_result)
        if isinstance(raw_data.release_decision, dict):
            raw_data.release_decision = _dict_to_release_decision(raw_data.release_decision)

    return raw_data


class AssembleReportTool(BaseTool):
    """组装 12 章测试报告"""
    
    name = "s10_assemble_report"
    description = "将 S1-S9 各阶段数据组装为 12 章完整测试报告，支持中文标签"
    parameters = {
        "type": "object",
        "properties": {
            "report_data": {
                "type": "object",
                "description": "报告数据（包含 S1-S9 各阶段输出）"
            },
            "project_name": {
                "type": "string",
                "description": "项目名称"
            }
        },
        "required": ["report_data"]
    }
    
    def execute(self, **kwargs) -> ToolResult:
        try:
            DataLoader, ReportAssembler, *_ = _import_s10()
            assembler = ReportAssembler()

            data = kwargs.get("report_data", {})
            # LLM 传来的是 dict，ReportAssembler.assemble() 需要 ReportData dataclass
            # 使用 DataLoader 进行转换，若已经是 ReportData 则直接使用
            data = _normalize_report_data(data)

            chapters = assembler.assemble(data)
            
            chapter_count = len(chapters) if chapters else 0
            # 返回完整 chapter 数据（序列化为 dict），而不是只返回标题字符串
            # 否则 LLM 拿到标题列表后传给 generate_docx/html 时丢失所有内容
            chapter_dicts = [_chapter_to_dict(c) for c in chapters] if chapters else []
            chapter_names = [d.get("title", "") for d in chapter_dicts]
            
            return ToolResult(
                success=True,
                data={"chapter_count": chapter_count, "chapter_titles": chapter_names, "chapters": chapter_dicts},
                summary=f"报告组装完成: {chapter_count} 章"
            )
        except Exception as e:
            return ToolResult(success=False, error=f"报告组装失败: {e}")


class GenerateDocxTool(BaseTool):
    """生成 Word 报告"""
    
    name = "s10_generate_docx"
    description = "将报告数据渲染为 .docx 文件，支持样式、表格、封面和目录"
    parameters = {
        "type": "object",
        "properties": {
            "chapters": {
                "type": "array",
                "description": "报告章节列表（由 s10_assemble_report 产出）"
            },
            "report_data": {
                "type": "object",
                "description": "报告数据"
            },
            "project_name": {
                "type": "string",
                "description": "项目名称"
            },
            "output_path": {
                "type": "string",
                "description": "输出 .docx 文件路径"
            }
        },
        "required": ["chapters"]
    }
    
    def execute(self, **kwargs) -> ToolResult:
        try:
            _, _, TemplateEngine, *_ = _import_s10()
            engine = TemplateEngine()

            # LLM 传来的 chapters 可能是 dict 列表，需转为 ReportChapter dataclass
            chapters = _normalize_chapters(kwargs.get("chapters", []))

            # report_data dict→ReportData（含嵌套 S9 dataclass 转换）
            report_data = _normalize_report_data(kwargs.get("report_data"))

            # output_path 归一化：强制使用 run_dir/reports/
            output_path = _resolve_output_path(
                kwargs.get("output_path", ""), "测试报告.docx"
            )
            if not output_path:
                return ToolResult(success=False, error="无法确定输出路径")

            docx_path = engine.render_docx(
                chapters=chapters,
                output_path=output_path,
                data=report_data,
                project_name=_get_project_name() or kwargs.get("project_name", ""),
            )
            
            return ToolResult(
                success=True,
                data={"docx_path": docx_path},
                summary=f"Word 报告生成完成: {docx_path}",
                artifacts={"docx_path": docx_path}
            )
        except Exception as e:
            return ToolResult(success=False, error=f"Word 报告生成失败: {e}")


class GenerateHTMLTool(BaseTool):
    """生成 HTML 报告"""
    
    name = "s10_generate_html"
    description = "将报告数据渲染为 HTML 文件，支持响应式布局和样式"
    parameters = {
        "type": "object",
        "properties": {
            "chapters": {
                "type": "array",
                "description": "报告章节列表（由 s10_assemble_report 产出）"
            },
            "report_data": {
                "type": "object",
                "description": "报告数据"
            },
            "project_name": {
                "type": "string",
                "description": "项目名称"
            },
            "output_path": {
                "type": "string",
                "description": "输出 .html 文件路径"
            }
        },
        "required": ["chapters"]
    }
    
    def execute(self, **kwargs) -> ToolResult:
        try:
            _, _, TemplateEngine, *_ = _import_s10()
            engine = TemplateEngine()

            # LLM 传来的 chapters 可能是 dict 列表，需转为 ReportChapter dataclass
            chapters = _normalize_chapters(kwargs.get("chapters", []))

            # report_data dict→ReportData（含嵌套 S9 dataclass 转换）
            report_data = _normalize_report_data(kwargs.get("report_data"))

            # output_path 归一化：强制使用 run_dir/reports/
            output_path = _resolve_output_path(
                kwargs.get("output_path", ""), "测试报告.html"
            )
            if not output_path:
                return ToolResult(success=False, error="无法确定输出路径")

            html_path = engine.render_html(
                chapters=chapters,
                output_path=output_path,
                data=report_data,
                project_name=_get_project_name() or kwargs.get("project_name", ""),
            )
            
            return ToolResult(
                success=True,
                data={"html_path": html_path},
                summary=f"HTML 报告生成完成: {html_path}",
                artifacts={"html_path": html_path}
            )
        except Exception as e:
            return ToolResult(success=False, error=f"HTML 报告生成失败: {e}")


class GenerateDashboardTool(BaseTool):
    """生成 ECharts Dashboard"""
    
    name = "s10_generate_dashboard"
    description = "生成交互式 HTML Dashboard，包含质量评分雷达图、风险矩阵热力图、各域通过率柱状图和趋势折线图"
    parameters = {
        "type": "object",
        "properties": {
            "report_data": {
                "type": "object",
                "description": "报告数据"
            },
            "output_path": {
                "type": "string",
                "description": "输出 Dashboard HTML 文件路径"
            },
            "config": {
                "type": "object",
                "description": "Dashboard 配置（主题、尺寸等）"
            }
        },
        "required": ["report_data"]
    }
    
    @staticmethod
    def _default_dashboard_path() -> str:
        """默认 dashboard 输出路径"""
        return _resolve_output_path("", "dashboard.html")

    def execute(self, **kwargs) -> ToolResult:
        try:
            _, _, _, DashboardGenerator, _ = _import_s10()
            generator = DashboardGenerator()

            # LLM 传来的 report_data 是 dict，需转为 ReportData 并转换嵌套的 S9 dataclass
            report_data = _normalize_report_data(kwargs.get("report_data"))

            # output_path 归一化：强制使用 run_dir/reports/
            output_path = _resolve_output_path(
                kwargs.get("output_path", ""), "dashboard.html"
            )
            if not output_path:
                return ToolResult(success=False, error="无法确定输出路径")

            result = generator.generate(
                data=report_data,
                output_path=output_path,
                config=kwargs.get("config"),
            )

            # DashboardGenerator 可能返回 HTML 字符串而非文件路径
            if result and not result.endswith(".html"):
                # 返回的是 HTML 内容 → 自动写入文件
                from shared import get_run_dir
                _run = get_run_dir()
                if _run:
                    _fallback = _run / "reports" / f"{_get_project_name() or '测试报告'}_dashboard.html"
                    _fallback.parent.mkdir(parents=True, exist_ok=True)
                    with open(_fallback, "w", encoding="utf-8") as f:
                        f.write(result)
                    dashboard_path = str(_fallback)
                else:
                    dashboard_path = ""
            else:
                dashboard_path = result
            
            return ToolResult(
                success=True,
                data={"dashboard_path": dashboard_path},
                summary=f"Dashboard 生成完成: {dashboard_path}",
                artifacts={"dashboard_path": dashboard_path}
            )
        except Exception as e:
            return ToolResult(success=False, error=f"Dashboard 生成失败: {e}")


class SaveKnowledgeTool(BaseTool):
    """保存测试经验知识"""
    
    name = "s10_save_knowledge"
    description = "将测试经验知识持久化存储，支持标签检索、全文搜索、引用关系和统计分析"
    parameters = {
        "type": "object",
        "properties": {
            "title": {
                "type": "string",
                "description": "知识条目标题"
            },
            "content": {
                "type": "string",
                "description": "知识条目内容"
            },
            "tags": {
                "type": "array",
                "items": {"type": "string"},
                "description": "标签列表"
            },
            "category": {
                "type": "string",
                "description": "知识分类"
            },
            "search_query": {
                "type": "string",
                "description": "搜索关键词（用于检索已有知识，不与 title 同时使用）"
            },
            "action": {
                "type": "string",
                "description": "操作类型: save（保存新知识）/ search（搜索知识）",
                "enum": ["save", "search"]
            }
        },
        "required": ["action"]
    }
    
    def execute(self, **kwargs) -> ToolResult:
        try:
            _, _, _, _, KnowledgeStore = _import_s10()
            store = KnowledgeStore()
            store.load()
            
            action = kwargs.get("action", "save")
            
            if action == "search":
                query = kwargs.get("search_query", "")
                results = store.search_by_tag(query) if query else []
                return ToolResult(
                    success=True,
                    data={"results_count": len(results) if results else 0},
                    summary=f"知识搜索完成: 找到 {len(results) if results else 0} 条"
                )
            else:
                # 保存知识
                from skills.s10_report import KnowledgeEntry
                # 自动生成 entry_id（时间戳 + 序号）
                _auto_id = f"ke_{int(time.time() * 1000)}"
                entry = KnowledgeEntry(
                    entry_id=_auto_id,
                    title=kwargs.get("title", ""),
                    content=kwargs.get("content", ""),
                    tags=kwargs.get("tags", []),
                    category=kwargs.get("category", ""),
                )
                entry_id = store.add_entry(entry)
                store.save()
                
                return ToolResult(
                    success=True,
                    data={"entry_id": entry_id},
                    summary=f"知识保存完成: {entry_id}"
                )
        except Exception as e:
            return ToolResult(success=False, error=f"知识操作失败: {e}")


def get_s10_tools() -> list[BaseTool]:
    """获取 S10 阶段所有工具实例"""
    return [
        AssembleReportTool(),
        GenerateDocxTool(),
        GenerateHTMLTool(),
        GenerateDashboardTool(),
        SaveKnowledgeTool(),
    ]
