"""
S6.3 - 断言引擎
==================
支持多种断言类型：状态码/JSON路径/Schema/响应时间/Header
"""

from dataclasses import dataclass
from typing import Any, Optional
from enum import Enum
import re


class AssertionType(Enum):
    STATUS_CODE = "status_code"
    JSON_PATH = "json_path"
    SCHEMA = "schema"
    HEADER = "header"
    RESPONSE_TIME = "response_time"
    BODY_CONTAINS = "body_contains"


class AssertionOperator(Enum):
    EQ = "eq"           # 等于
    NEQ = "neq"         # 不等于
    GT = "gt"           # 大于
    LT = "lt"           # 小于
    GTE = "gte"         # 大于等于
    LTE = "lte"         # 小于等于
    CONTAINS = "contains"   # 包含
    NOT_CONTAINS = "not_contains"
    IN = "in"           # 在集合中
    REGEX = "regex"     # 正则匹配
    EXISTS = "exists"   # 存在
    NOT_EXISTS = "not_exists"


@dataclass
class AssertionResult:
    """断言结果"""
    assertion_type: str
    operator: str
    expected: Any
    actual: Any
    passed: bool = False
    message: str = ""


class AssertionEngine:
    """
    S6.3 断言引擎
    执行各种类型的断言
    """

    def evaluate(self, assertions: list[dict], response) -> list[AssertionResult]:
        """
        执行断言列表

        Args:
            assertions: 断言定义列表
            response: API响应对象

        Returns:
            AssertionResult列表
        """
        results = []
        for assertion in assertions:
            result = self._evaluate_single(assertion, response)
            results.append(result)
        return results

    def _evaluate_single(self, assertion: dict, response) -> AssertionResult:
        """执行单个断言"""
        atype = assertion.get("type", "status_code")
        operator = assertion.get("operator", "eq")
        expected = assertion.get("expected")
        json_path = assertion.get("json_path", "")

        # 提取实际值
        actual = self._extract_actual(atype, json_path, response)

        # 比较
        passed = self._compare(operator, actual, expected)

        return AssertionResult(
            assertion_type=atype,
            operator=operator,
            expected=expected,
            actual=actual,
            passed=passed,
            message=self._build_message(atype, operator, expected, actual, passed),
        )

    def _extract_actual(self, atype: str, json_path: str, response) -> Any:
        """根据断言类型提取实际值"""
        if atype == "status_code":
            return getattr(response, "status_code", 0) if response else 0
        elif atype == "json_path":
            return self._extract_json_path(getattr(response, "body", {}), json_path)
        elif atype == "response_time":
            return getattr(response, "elapsed_ms", 0) if response else 0
        elif atype == "header":
            header_name = json_path  # 复用json_path字段传header名
            headers = getattr(response, "headers", {}) if response else {}
            return headers.get(header_name)
        return None

    def _extract_json_path(self, data: dict, path: str) -> Any:
        """
        简易JSON路径提取
        支持 $.data.id 格式
        """
        if not path or not data:
            return None

        # 去掉 $. 前缀
        path = path.lstrip("$.")

        keys = path.split(".")
        current = data
        for key in keys:
            if isinstance(current, dict):
                current = current.get(key)
            elif isinstance(current, list) and key.isdigit():
                idx = int(key)
                current = current[idx] if idx < len(current) else None
            else:
                return None
        return current

    def _compare(self, operator: str, actual: Any, expected: Any) -> bool:
        """比较操作"""
        try:
            if operator == "eq":
                return actual == expected
            elif operator == "neq":
                return actual != expected
            elif operator == "gt":
                return float(actual) > float(expected)
            elif operator == "lt":
                return float(actual) < float(expected)
            elif operator == "gte":
                return float(actual) >= float(expected)
            elif operator == "lte":
                return float(actual) <= float(expected)
            elif operator == "contains":
                return str(expected) in str(actual)
            elif operator == "not_contains":
                return str(expected) not in str(actual)
            elif operator == "in":
                return actual in expected
            elif operator == "regex":
                return bool(re.search(str(expected), str(actual)))
            elif operator == "exists":
                return actual is not None
            elif operator == "not_exists":
                return actual is None
        except (TypeError, ValueError):
            return False
        return False

    def _build_message(self, atype, operator, expected, actual, passed) -> str:
        """构建断言消息"""
        status = "✓" if passed else "✗"
        return f"{status} {atype} {operator}: expected={expected}, actual={actual}"
