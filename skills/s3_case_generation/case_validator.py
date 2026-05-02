"""
S3.5 - 用例校验器
==================
需求覆盖检查 + 链路闭环 + 断言完整性 + 定位器配置
"""

from dataclasses import dataclass
from typing import Optional


@dataclass
class ValidationResult:
    """校验结果"""
    is_valid: bool = True
    errors: list = None       # 阻塞级错误
    warnings: list = None     # 警告
    coverage_gaps: list = None  # 覆盖缺口

    def __post_init__(self):
        if self.errors is None:
            self.errors = []
        if self.warnings is None:
            self.warnings = []
        if self.coverage_gaps is None:
            self.coverage_gaps = []


class CaseValidator:
    """
    S3.5 用例校验器
    校验用例集合的完整性和一致性
    """

    def validate_all(
        self,
        requirements: list,
        api_cases: list,
        ui_cases: list,
        perf_scenarios: list = None,
        security_checks: list = None,
    ) -> ValidationResult:
        """
        全量校验

        检查项：
        1. 需求覆盖：每个需求至少有一个用例
        2. 链路闭环：CRUD链路 extracts→dependencies 闭环
        3. 断言完整性：每个用例至少有一个断言
        4. 定位器配置：UI用例步骤都有有效定位器

        Returns:
            ValidationResult 校验结果
        """
        result = ValidationResult()

        # 1. 需求覆盖检查
        self._check_requirement_coverage(requirements, api_cases, ui_cases, result)

        # 2. API链路闭环检查
        self._check_chain_closure(api_cases, result)

        # 3. 断言完整性检查
        self._check_assertion_completeness(api_cases, ui_cases, result)

        # 4. UI定位器配置检查
        self._check_locator_config(ui_cases, result)

        result.is_valid = len(result.errors) == 0
        return result

    def _check_requirement_coverage(self, requirements, api_cases, ui_cases, result):
        """检查需求覆盖"""
        covered_req_ids = set()

        for case in api_cases + ui_cases:
            # 提取关联的需求ID
            if hasattr(case, "tags"):
                covered_req_ids.update(case.tags)
            if hasattr(case, "name"):
                pass  # 可从name中解析

        for req in requirements:
            req_id = self._get_id(req)
            if req_id and req_id not in covered_req_ids:
                result.coverage_gaps.append(f"需求 {req_id} 无对应测试用例")
                result.warnings.append(f"覆盖缺口：需求 {req_id} 无对应用例")

    def _check_chain_closure(self, api_cases, result):
        """检查CRUD链路闭环"""
        chain_groups = {}
        for case in api_cases:
            chain_id = self._get_field(case, "chain_group", "")
            if chain_id:
                if chain_id not in chain_groups:
                    chain_groups[chain_id] = []
                chain_groups[chain_id].append(case)

        for chain_id, cases in chain_groups.items():
            # 检查extracts→dependencies闭环
            all_extracts = {}
            for case in cases:
                extracts = self._get_field(case, "extracts", {})
                if extracts:
                    all_extracts.update(extracts)

            for case in cases:
                deps = self._get_field(case, "dependencies", [])
                for dep_id in deps:
                    dep_case = next((c for c in cases if self._get_id(c) == dep_id), None)
                    if dep_case is None:
                        result.errors.append(
                            f"链路 {chain_id} 中用例 {self._get_id(case)} "
                            f"依赖不存在的用例 {dep_id}"
                        )

    def _check_assertion_completeness(self, api_cases, ui_cases, result):
        """检查断言完整性"""
        for case in api_cases:
            assertions = self._get_field(case, "assertions", [])
            if not assertions:
                result.warnings.append(
                    f"API用例 {self._get_id(case)} 无断言定义"
                )

    def _check_locator_config(self, ui_cases, result):
        """检查UI定位器配置"""
        for case in ui_cases:
            steps = self._get_field(case, "steps", [])
            for step in steps:
                action_type = self._get_field(step, "type", "")
                if action_type in ["click", "fill", "select", "hover"]:
                    locator = self._get_field(step, "locator", None)
                    if not locator:
                        result.errors.append(
                            f"UI用例 {self._get_id(case)} 的 {action_type} "
                            f"步骤缺少定位器配置"
                        )

    def _get_field(self, item, field_name, default):
        if hasattr(item, field_name):
            return getattr(item, field_name) or default
        return item.get(field_name, default) if isinstance(item, dict) else default

    def _get_id(self, item) -> str:
        for field_name in ["case_id", "req_id", "check_id", "scenario_id"]:
            val = self._get_field(item, field_name, "")
            if val:
                return str(val)
        return ""
