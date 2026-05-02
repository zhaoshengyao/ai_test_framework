"""
S6.2 - 请求构建器
==================
构建HTTP请求，支持变量注入和数据驱动
"""

from dataclasses import dataclass, field
from typing import Optional
import json


@dataclass
class APIRequest:
    """API请求"""
    method: str = "GET"
    url: str = ""
    headers: dict = field(default_factory=dict)
    params: dict = field(default_factory=dict)
    body: Optional[dict] = None
    timeout: int = 30


@dataclass
class APIResponse:
    """API响应"""
    status_code: int = 0
    headers: dict = field(default_factory=dict)
    body: dict = field(default_factory=dict)
    elapsed_ms: float = 0
    raw_text: str = ""


class RequestBuilder:
    """
    S6.2 请求构建器
    构建HTTP请求，支持模板变量替换
    """

    def __init__(self, base_url: str = "", default_headers: dict = None):
        self.base_url = base_url.rstrip("/")
        self.default_headers = default_headers or {}

    def build_request(self, case: dict, variables: dict = None) -> APIRequest:
        """
        从用例定义构建API请求

        Args:
            case: API测试用例定义
            variables: 变量池（用于模板替换）

        Returns:
            APIRequest 构建好的请求
        """
        variables = variables or {}

        # 构建URL
        endpoint = case.get("api_endpoint", "")
        url = self._resolve_variables(f"{self.base_url}{endpoint}", variables)

        # 构建请求头
        headers = {**self.default_headers}
        case_headers = case.get("headers", {})
        headers.update(case_headers)
        headers = {k: self._resolve_variables(str(v), variables) for k, v in headers.items()}

        # 构建查询参数
        params = case.get("params", {})
        params = {k: self._resolve_variables(str(v), variables) for k, v in params.items()}

        # 构建请求体
        body = case.get("body", {})
        if body:
            body_str = json.dumps(body)
            body_str = self._resolve_variables(body_str, variables)
            body = json.loads(body_str)

        return APIRequest(
            method=case.get("method", "GET").upper(),
            url=url,
            headers=headers,
            params=params,
            body=body,
        )

    def _resolve_variables(self, template: str, variables: dict) -> str:
        """模板变量替换 {{var_name}} → 实际值"""
        for key, value in variables.items():
            placeholder = "{{" + key + "}}"
            template = template.replace(placeholder, str(value))
        return template
