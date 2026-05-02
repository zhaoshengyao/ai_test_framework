"""
S1.2 - 需求提取器
==================
三来源优先级：API文档自动提取 > 文档解析 > 手动配置
"""

from dataclasses import dataclass, field
from typing import Optional
from enum import Enum


class RequirementSource(Enum):
    """需求来源"""
    API_DOC = "api_doc"           # API文档自动提取（最高优先级）
    DOC_PARSE = "doc_parse"       # 文档解析
    MANUAL = "manual"             # 手动配置


class RequirementCategory(Enum):
    """需求类别"""
    FUNCTIONAL = "functional"
    API = "api"
    PERFORMANCE = "performance"
    SECURITY = "security"


class Priority(Enum):
    """需求优先级"""
    P0 = "P0"  # 阻塞级
    P1 = "P1"  # 重要
    P2 = "P2"  # 一般

    @classmethod
    def _from_any(cls, value) -> "Priority":
        """兼容 LLM 输出的多种优先级格式
        
        支持格式：
        - 枚举值: "P0", "P1", "P2"
        - 枚举名: Priority.P0
        - 常见别名: "high"→P0, "medium"→P1, "low"→P2,
                     "critical"→P0, "major"→P1, "minor"→P2
        - 数字: 0→P0, 1→P1, 2→P2
        """
        if isinstance(value, cls):
            return value
        
        # 字符串映射
        _alias = {
            "high": cls.P0, "critical": cls.P0, "urgent": cls.P0,
            "medium": cls.P1, "normal": cls.P1, "major": cls.P1,
            "low": cls.P2, "minor": cls.P2,
            "p0": cls.P0, "p1": cls.P1, "p2": cls.P2,
        }
        
        if isinstance(value, str):
            key = value.strip().lower()
            if key in _alias:
                return _alias[key]
            # 直接尝试枚举值（大写）
            for member in cls:
                if member.value == value.strip():
                    return member
        
        if isinstance(value, (int, float)):
            int_val = int(value)
            mapping = {0: cls.P0, 1: cls.P1, 2: cls.P2}
            return mapping.get(int_val, cls.P2)
        
        # 默认 P1
        return cls.P1


@dataclass
class StructuredRequirement:
    """结构化需求"""
    req_id: str
    title: str
    priority: Priority = Priority.P1
    category: RequirementCategory = RequirementCategory.FUNCTIONAL
    source: RequirementSource = RequirementSource.MANUAL
    acceptance_criteria: list = field(default_factory=list)
    related_apis: list = field(default_factory=list)
    related_pages: list = field(default_factory=list)
    description: str = ""


class RequirementExtractor:
    """
    S1.2 需求提取器
    从三个来源提取结构化需求，按优先级合并去重
    """

    def __init__(self):
        self.requirements: list[StructuredRequirement] = []

    def extract_from_api_doc(self, api_doc_url: str, api_doc_type: str = "openapi") -> list[StructuredRequirement]:
        """
        从API文档自动提取需求（最高优先级）

        Args:
            api_doc_url: API文档URL
            api_doc_type: 文档类型 openapi/swagger/apifox

        Returns:
            提取的结构化需求列表
        """
        # TODO: 实现API文档解析
        # 1. 请求API文档
        # 2. 解析endpoints → 每个endpoint生成一个API类需求
        # 3. 解析schemas → 数据校验需求
        # 4. 解析security → 安全需求
        api_requirements = []
        return api_requirements

    def extract_from_docs(self, doc_paths: list[str]) -> list[StructuredRequirement]:
        """
        从文档解析需求（第二优先级）

        Args:
            doc_paths: 文档路径列表（支持md/docx/pdf）

        Returns:
            提取的结构化需求列表
        """
        # TODO: 实现文档解析
        # 1. 读取文档内容
        # 2. NLP提取需求语句
        # 3. 分类和优先级标注
        # 4. 关联API端点和页面
        doc_requirements = []
        return doc_requirements

    def extract_from_manual(self, manual_requirements: list[dict]) -> list[StructuredRequirement]:
        """
        从手动配置提取需求（最低优先级）

        Args:
            manual_requirements: 手动配置的需求字典列表

        Returns:
            结构化需求列表
        """
        manual_reqs = []
        for raw in manual_requirements:
            req = StructuredRequirement(
                req_id=raw.get("req_id", f"REQ-M-{len(manual_reqs)+1:03d}"),
                title=raw.get("title", ""),
                priority=Priority._from_any(raw.get("priority", "P1")),
                category=RequirementCategory(raw.get("category", "functional")),
                source=RequirementSource.MANUAL,
                acceptance_criteria=raw.get("acceptance_criteria", []),
                related_apis=raw.get("related_apis", []),
                related_pages=raw.get("related_pages", []),
                description=raw.get("description", ""),
            )
            manual_reqs.append(req)
        return manual_reqs

    def merge_requirements(
        self,
        api_reqs: list[StructuredRequirement],
        doc_reqs: list[StructuredRequirement],
        manual_reqs: list[StructuredRequirement],
    ) -> list[StructuredRequirement]:
        """
        合并三个来源的需求，去重（优先级：API文档 > 文档解析 > 手动配置）
        
        去重策略：相同related_apis的需求，保留高优先级来源
        """
        merged = {}
        # 按优先级顺序添加，低优先级来源的重复项被覆盖
        for reqs in [manual_reqs, doc_reqs, api_reqs]:
            for req in reqs:
                key = self._dedup_key(req)
                if key:
                    merged[key] = req  # 高优先级覆盖低优先级
                else:
                    # 无去重key的独立需求直接保留
                    merged[f"{req.source.value}_{req.req_id}"] = req

        self.requirements = list(merged.values())
        return self.requirements

    def _dedup_key(self, req: StructuredRequirement) -> Optional[str]:
        """生成去重key：基于related_apis的第一项"""
        if req.related_apis:
            return req.related_apis[0]
        return None

    def get_summary(self) -> dict:
        """获取需求统计摘要"""
        total = len(self.requirements)
        by_category = {}
        by_priority = {}
        by_source = {}

        for req in self.requirements:
            by_category[req.category.value] = by_category.get(req.category.value, 0) + 1
            by_priority[req.priority.value] = by_priority.get(req.priority.value, 0) + 1
            by_source[req.source.value] = by_source.get(req.source.value, 0) + 1

        return {
            "total": total,
            "by_category": by_category,
            "by_priority": by_priority,
            "by_source": by_source,
        }
