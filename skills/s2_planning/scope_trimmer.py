"""
S2.2 - 范围裁剪器
==================
根据变更级别裁剪测试范围
"""

from dataclasses import dataclass
from typing import Optional


@dataclass
class TestScope:
    """测试范围"""
    include_requirements: list   # 包含的需求ID
    include_apis: list            # 包含的API端点
    include_pages: list           # 包含的页面
    priority_filter: list         # 优先级过滤 (e.g. ["P0"] or ["P0", "P1"])
    domains: list                 # 包含的测试域 (e.g. ["functional", "api"])
    scope_description: str        # 范围描述


# 变更级别 → 默认范围策略
SCOPE_POLICIES = {
    "major": {
        "priority_filter": ["P0", "P1", "P2"],
        "domains": ["functional", "api", "performance", "security"],
        "description": "全量测试：所有优先级+所有域",
    },
    "minor": {
        "priority_filter": ["P0", "P1"],
        "domains": ["functional", "api"],
        "description": "重点测试：P0+P1 + 功能+接口",
    },
    "patch": {
        "priority_filter": ["P0"],
        "domains": ["functional", "api"],
        "description": "冒烟测试：P0 + 核心功能+核心接口",
    },
    "none": {
        "priority_filter": ["P0"],
        "domains": ["functional"],
        "description": "最小范围：P0 + 核心功能",
    },
}


class ScopeTrimmer:
    """
    S2.2 范围裁剪器
    根据变更级别和策略裁剪测试范围
    """

    def trim(
        self,
        change_level: str,
        all_requirements: list,
        changed_apis: Optional[list] = None,
        changed_pages: Optional[list] = None,
    ) -> TestScope:
        """
        裁剪测试范围

        Args:
            change_level: 变更级别 major/minor/patch/none
            all_requirements: 全部需求列表
            changed_apis: 变更的API列表
            changed_pages: 变更的页面列表

        Returns:
            TestScope 裁剪后的测试范围
        """
        policy = SCOPE_POLICIES.get(change_level, SCOPE_POLICIES["none"])
        priority_filter = policy["priority_filter"]
        domains = policy["domains"]

        # 按优先级过滤需求
        included_reqs = [
            r for r in all_requirements
            if self._get_priority(r) in priority_filter
        ]

        # 变更关联：minor/patch级别追加变更相关的需求
        if change_level in ["minor", "patch"]:
            change_related = self._find_change_related(
                all_requirements, changed_apis or [], changed_pages or []
            )
            included_reqs = list(set(included_reqs + change_related))

        return TestScope(
            include_requirements=[self._get_req_id(r) for r in included_reqs],
            include_apis=changed_apis or [],
            include_pages=changed_pages or [],
            priority_filter=priority_filter,
            domains=domains,
            scope_description=policy["description"],
        )

    def _get_priority(self, req) -> str:
        """获取需求优先级"""
        if hasattr(req, "priority"):
            return req.priority.value if hasattr(req.priority, "value") else str(req.priority)
        return req.get("priority", "P1") if isinstance(req, dict) else "P1"

    def _get_req_id(self, req) -> str:
        """获取需求ID"""
        if hasattr(req, "req_id"):
            return req.req_id
        return req.get("req_id", "") if isinstance(req, dict) else ""

    def _find_change_related(self, all_reqs, changed_apis, changed_pages) -> list:
        """查找变更关联的需求"""
        related = []
        for req in all_reqs:
            req_apis = getattr(req, "related_apis", None) or (req.get("related_apis", []) if isinstance(req, dict) else [])
            req_pages = getattr(req, "related_pages", None) or (req.get("related_pages", []) if isinstance(req, dict) else [])

            if any(api in changed_apis for api in req_apis):
                related.append(req)
            elif any(page in changed_pages for page in req_pages):
                related.append(req)
        return related
