"""
S10 - 报告与知识管理
=====================
模块：数据加载器 / 报告组装器(12章) / 模板引擎(docx+html) / Dashboard生成器(ECharts) / 知识库管理器
"""

from .data_loader import DataLoader, ReportData, ProjectInfo, TestScopeInfo, StrategyInfo
from .report_assembler import ReportAssembler, ReportChapter, REPORT_CHAPTERS
from .template_engine import TemplateEngine, STYLE_CONFIG
from .dashboard_generator import DashboardGenerator, DashboardConfig
from .knowledge_store import KnowledgeStore, KnowledgeEntry

__all__ = [
    # 数据加载
    "DataLoader", "ReportData", "ProjectInfo", "TestScopeInfo", "StrategyInfo",
    # 报告组装
    "ReportAssembler", "ReportChapter", "REPORT_CHAPTERS",
    # 模板引擎
    "TemplateEngine", "STYLE_CONFIG",
    # Dashboard
    "DashboardGenerator", "DashboardConfig",
    # 知识库
    "KnowledgeStore", "KnowledgeEntry",
]
