"""
S3.1 - API用例生成器
====================
从API文档自动生成接口测试用例，支持CRUD链路编排。

增强：直接消费 OpenAPIParseResult，实现从文档到用例的全自动生成。

专利点：
- 基于 OpenAPI 语义的 CRUD 链路自动编排
- 参数依赖自动注入（从依赖图推导参数传递链）
- 响应断言智能推导（根据 schema 和状态码自动生成断言）
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional
from enum import Enum

# 从 openapi_parser 导入数据模型
from .openapi_parser import (
    OpenAPIParseResult,
    EndpointInfo,
    ParameterInfo,
    RequestBodyInfo,
    ResponseInfo,
    CRUDOperation,
    HTTPMethod as ParserHTTPMethod,
    ParameterLocation,
)


class HTTPMethod(Enum):
    GET = "GET"
    POST = "POST"
    PUT = "PUT"
    PATCH = "PATCH"
    DELETE = "DELETE"


@dataclass
class APIAssertion:
    """断言定义"""
    type: str          # status_code / json_path / schema / header / response_time
    operator: str      # eq / neq / contains / gt / lt / in / regex / exists
    expected: Any = None
    json_path: str = ""  # 用于json_path类型断言


@dataclass
class APITestCase:
    """API测试用例"""
    case_id: str
    name: str
    priority: str = "P1"
    api_endpoint: str = ""
    method: str = "GET"
    headers: dict[str, str] = field(default_factory=dict)
    params: dict[str, Any] = field(default_factory=dict)
    body: dict[str, Any] = field(default_factory=dict)
    assertions: list[APIAssertion] = field(default_factory=list)
    chain_group: str = ""       # CRUD链路组ID
    extracts: dict[str, str] = field(default_factory=dict)    # 响应提取 {"var_name": "json_path"}
    dependencies: list[str] = field(default_factory=list)  # 依赖的case_id列表
    data_factory: dict[str, Any] = field(default_factory=dict)   # 数据工厂配置
    tags: list[str] = field(default_factory=list)
    # 新增：来源端点引用
    source_endpoint: Optional[EndpointInfo] = field(default=None, repr=False)


# CRUD链路模板：同路径自动编排 POST→GET→PUT→DELETE
CRUD_CHAIN_TEMPLATE = [
    {"method": "POST", "crud": CRUDOperation.CREATE, "name_suffix": "创建", "priority": "P0"},
    {"method": "GET", "crud": CRUDOperation.LIST, "name_suffix": "列表查询", "priority": "P0"},
    {"method": "GET", "crud": CRUDOperation.READ, "name_suffix": "详情查询", "priority": "P0"},
    {"method": "PUT", "crud": CRUDOperation.UPDATE, "name_suffix": "更新", "priority": "P1"},
    {"method": "DELETE", "crud": CRUDOperation.DELETE, "name_suffix": "删除", "priority": "P0"},
]


class APICaseGenerator:
    """
    S3.1 API用例生成器
    从API文档端点自动生成测试用例
    """

    def __init__(self) -> None:
        self.cases: list[APITestCase] = []
        self._case_counter = 0
        self._operation_to_case: dict[str, str] = {}  # operation_id -> case_id 映射

    # ── 公开接口 ──

    def generate_from_openapi(self, parse_result: OpenAPIParseResult) -> list[APITestCase]:
        """
        从 OpenAPI 解析结果自动生成 API 测试用例

        利用解析结果中的：
        - endpoints: 端点详细信息（参数、请求体、响应）
        - crud_map: 资源 CRUD 映射（用于链路编排）
        - dependency_graph: 端点间依赖关系（用于参数传递）

        Args:
            parse_result: OpenAPI 文档解析结果

        Returns:
            生成的 API 测试用例列表
        """
        self.cases = []
        self._case_counter = 0
        self._operation_to_case = {}

        # 1. 优先处理 CRUD 链路（资源完备的 CRUD 操作）
        processed_endpoints: set[str] = set()
        for resource_name, crud_ops in parse_result.crud_map.items():
            self._generate_crud_chain_from_parsed(resource_name, crud_ops)
            for endpoint in crud_ops.values():
                processed_endpoints.add(endpoint.operation_id)

        # 2. 处理非 CRUD 链路的独立端点
        for endpoint in parse_result.endpoints:
            if endpoint.operation_id not in processed_endpoints:
                self._generate_single_from_endpoint(endpoint)

        # 3. 基于依赖图注入参数传递关系
        self._inject_dependencies(parse_result)

        return self.cases

    def generate_from_endpoints(self, endpoints: list[dict[str, Any]]) -> list[APITestCase]:
        """
        从 API 端点列表生成用例（兼容旧接口）

        Args:
            endpoints: API端点列表，格式：
                [{"path": "/api/users", "method": "GET", "summary": "获取用户列表", ...}]

        Returns:
            生成的API测试用例列表
        """
        # 按路径分组，识别CRUD链路
        path_groups: dict[str, list[dict[str, Any]]] = {}
        for ep in endpoints:
            path = ep.get("path", "")
            if path not in path_groups:
                path_groups[path] = []
            path_groups[path].append(ep)

        # 生成用例
        for path, eps in path_groups.items():
            if self._is_crud_group(eps):
                self._generate_crud_chain(path, eps)
            else:
                for ep in eps:
                    self._generate_single_case(ep)

        return self.cases

    # ── CRUD 链路生成（从 OpenAPIParseResult）──

    def _generate_crud_chain_from_parsed(
        self,
        resource_name: str,
        crud_ops: dict[CRUDOperation, EndpointInfo],
    ) -> None:
        """从解析后的 CRUD 映射生成链路用例"""
        chain_id = f"CHAIN-{resource_name}"
        create_case_id: Optional[str] = None

        # 按 CRUD 顺序生成
        for template in CRUD_CHAIN_TEMPLATE:
            crud_type = template["crud"]
            endpoint = crud_ops.get(crud_type)
            if endpoint is None:
                continue

            case = self._create_case_from_endpoint(
                endpoint=endpoint,
                name_suffix=f"{resource_name}{template['name_suffix']}",
                chain_group=chain_id,
                priority=template["priority"],
            )

            # CREATE 用例：提取 ID
            if crud_type == CRUDOperation.CREATE:
                case.extracts = {"created_id": "$.data.id"}
                create_case_id = case.case_id
                # POST 请求体自动填充
                if endpoint.request_body:
                    case.body = self._build_request_body(endpoint.request_body)

            # READ/LIST/UPDATE/DELETE：依赖 CREATE
            elif create_case_id and crud_type in (
                CRUDOperation.READ, CRUDOperation.UPDATE,
                CRUDOperation.DELETE, CRUDOperation.LIST,
            ):
                case.dependencies = [create_case_id]
                # 路径参数注入
                for param in endpoint.parameters:
                    if param.location == ParameterLocation.PATH and param.name in ("id", "{id}"):
                        case.params[param.name] = "{{created_id}}"

            # UPDATE 请求体
            if crud_type == CRUDOperation.UPDATE and endpoint.request_body:
                case.body = self._build_request_body(endpoint.request_body)

            # 自动生成断言
            case.assertions = self._build_assertions(endpoint)

            # 记录映射
            self._operation_to_case[endpoint.operation_id] = case.case_id
            self.cases.append(case)

    # ── 独立端点用例生成 ──

    def _generate_single_from_endpoint(self, endpoint: EndpointInfo) -> None:
        """从解析的端点信息生成独立用例"""
        case = self._create_case_from_endpoint(
            endpoint=endpoint,
            name_suffix=endpoint.summary or "",
        )

        # 参数自动填充
        for param in endpoint.parameters:
            if param.location == ParameterLocation.PATH:
                # 路径参数需要有值来源
                if param.default is not None:
                    case.params[param.name] = param.default
                elif param.example is not None:
                    case.params[param.name] = param.example
                else:
                    case.params[param.name] = f"<{param.name}>"
            elif param.location == ParameterLocation.QUERY:
                if param.default is not None:
                    case.params[param.name] = param.default
                elif param.example is not None:
                    case.params[param.name] = param.example
                elif param.enum_values:
                    case.params[param.name] = param.enum_values[0]
            elif param.location == ParameterLocation.HEADER:
                if param.default is not None:
                    case.headers[param.name] = str(param.default)
                elif param.example is not None:
                    case.headers[param.name] = str(param.example)

        # 请求体
        if endpoint.request_body:
            case.body = self._build_request_body(endpoint.request_body)

        # 断言
        case.assertions = self._build_assertions(endpoint)

        self._operation_to_case[endpoint.operation_id] = case.case_id
        self.cases.append(case)

    # ── 依赖注入 ──

    def _inject_dependencies(self, parse_result: OpenAPIParseResult) -> None:
        """基于依赖图注入参数传递关系"""
        for case in self.cases:
            if not case.source_endpoint:
                continue

            op_id = case.source_endpoint.operation_id
            dep_op_ids = parse_result.dependency_graph.get(op_id, [])

            for dep_op_id in dep_op_ids:
                dep_case_id = self._operation_to_case.get(dep_op_id)
                if dep_case_id and dep_case_id not in case.dependencies:
                    case.dependencies.append(dep_case_id)

    # ── 辅助方法 ──

    def _create_case_from_endpoint(
        self,
        endpoint: EndpointInfo,
        name_suffix: str = "",
        chain_group: str = "",
        priority: str = "P1",
    ) -> APITestCase:
        """从 EndpointInfo 创建测试用例"""
        self._case_counter += 1
        method = endpoint.method.value
        name_parts = [method, endpoint.path]
        if name_suffix:
            name_parts.append(name_suffix)
        name = " ".join(name_parts)

        return APITestCase(
            case_id=f"API-{self._case_counter:04d}",
            name=name,
            priority=priority,
            api_endpoint=endpoint.path,
            method=method,
            chain_group=chain_group,
            tags=endpoint.tags.copy(),
            source_endpoint=endpoint,
        )

    def _build_request_body(self, rb: RequestBodyInfo) -> dict[str, Any]:
        """根据请求体 schema 构建示例请求体"""
        body: dict[str, Any] = {}
        for field_info in rb.fields:
            # 只处理顶层字段
            if "." in field_info.name:
                continue
            # 优先使用 example，其次 default，再根据类型生成占位值
            if field_info.example is not None:
                body[field_info.name] = field_info.example
            elif field_info.default is not None:
                body[field_info.name] = field_info.default
            elif field_info.enum_values:
                body[field_info.name] = field_info.enum_values[0]
            else:
                body[field_info.name] = self._placeholder_for_type(field_info.data_type)
        return body

    @staticmethod
    def _placeholder_for_type(data_type: str) -> Any:
        """根据类型生成占位值"""
        type_lower = data_type.lower()
        if "integer" in type_lower or "int" in type_lower:
            return 0
        elif "number" in type_lower or "float" in type_lower or "double" in type_lower:
            return 0.0
        elif "boolean" in type_lower or "bool" in type_lower:
            return True
        elif "array" in type_lower:
            return []
        elif "date" in type_lower:
            return "2026-01-01"
        elif "email" in type_lower:
            return "test@example.com"
        else:
            return "string"

    def _build_assertions(self, endpoint: EndpointInfo) -> list[APIAssertion]:
        """根据端点信息自动推导断言"""
        assertions: list[APIAssertion] = []

        # 1. 状态码断言
        if endpoint.responses:
            # 取第一个 2xx 响应的状态码
            for resp in endpoint.responses:
                if resp.status_code.startswith("2"):
                    assertions.append(APIAssertion(
                        type="status_code",
                        operator="eq",
                        expected=int(resp.status_code),
                    ))
                    break
            else:
                # 没有 2xx，取第一个
                assertions.append(APIAssertion(
                    type="status_code",
                    operator="eq",
                    expected=int(endpoint.responses[0].status_code),
                ))
        else:
            # 默认 200
            assertions.append(APIAssertion(
                type="status_code",
                operator="eq",
                expected=200,
            ))

        # 2. 响应时间断言
        method = endpoint.method.value
        if method == "GET":
            assertions.append(APIAssertion(
                type="response_time",
                operator="lt",
                expected=3000,  # GET 3秒
            ))
        else:
            assertions.append(APIAssertion(
                type="response_time",
                operator="lt",
                expected=5000,  # 写操作 5秒
            ))

        # 3. Schema 验证断言（如果有响应 schema）
        for resp in endpoint.responses:
            if resp.status_code.startswith("2") and resp.schema_dict:
                assertions.append(APIAssertion(
                    type="schema",
                    operator="exists",
                    expected=True,
                    json_path="$",
                ))
                break

        # 4. CRUD 链路的语义断言
        if endpoint.crud_type == CRUDOperation.CREATE:
            assertions.append(APIAssertion(
                type="json_path",
                operator="exists",
                json_path="$.data.id",
            ))
        elif endpoint.crud_type in (CRUDOperation.READ, CRUDOperation.LIST):
            assertions.append(APIAssertion(
                type="json_path",
                operator="exists",
                json_path="$.data",
            ))

        return assertions

    # ── 旧接口兼容 ──

    def _is_crud_group(self, endpoints: list[dict[str, Any]]) -> bool:
        """判断是否为CRUD链路组"""
        methods = {ep.get("method", "").upper() for ep in endpoints}
        crud_methods = {"POST", "GET", "PUT", "DELETE"}
        return len(methods & crud_methods) >= 2

    def _generate_crud_chain(self, path: str, endpoints: list[dict[str, Any]]) -> None:
        """生成CRUD链路用例（旧接口）"""
        chain_id = f"CHAIN-{path.replace('/', '_').strip('_')}"
        created_id: Optional[str] = None

        # POST 创建
        post_ep = next((e for e in endpoints if e.get("method", "").upper() == "POST"), None)
        if post_ep:
            post_case = self._create_case(
                endpoint=post_ep,
                name_suffix="创建",
                chain_group=chain_id,
                priority="P0",
            )
            post_case.extracts = {"created_id": "$.data.id"}
            created_id = post_case.case_id
            self.cases.append(post_case)

        # GET 查询
        get_ep = next((e for e in endpoints if e.get("method", "").upper() == "GET"), None)
        if get_ep:
            get_case = self._create_case(
                endpoint=get_ep,
                name_suffix="查询",
                chain_group=chain_id,
                priority="P0",
            )
            if created_id:
                get_case.dependencies = [created_id]
                get_case.params = {"id": "{{created_id}}"}
            self.cases.append(get_case)

        # PUT 更新
        put_ep = next((e for e in endpoints if e.get("method", "").upper() in ["PUT", "PATCH"]), None)
        if put_ep:
            put_case = self._create_case(
                endpoint=put_ep,
                name_suffix="更新",
                chain_group=chain_id,
                priority="P1",
            )
            if created_id:
                put_case.dependencies = [created_id]
                put_case.params = {"id": "{{created_id}}"}
            self.cases.append(put_case)

        # DELETE 删除
        del_ep = next((e for e in endpoints if e.get("method", "").upper() == "DELETE"), None)
        if del_ep:
            del_case = self._create_case(
                endpoint=del_ep,
                name_suffix="删除",
                chain_group=chain_id,
                priority="P0",
            )
            if created_id:
                del_case.dependencies = [created_id]
                del_case.params = {"id": "{{created_id}}"}
            self.cases.append(del_case)

    def _generate_single_case(self, endpoint: dict[str, Any]) -> None:
        """生成独立API用例（旧接口）"""
        case = self._create_case(endpoint=endpoint)
        case.assertions = [
            APIAssertion(type="status_code", operator="eq", expected=200),
        ]
        self.cases.append(case)

    def _create_case(self, endpoint: dict[str, Any], name_suffix: str = "",
                     chain_group: str = "", priority: str = "P1") -> APITestCase:
        """创建API测试用例（旧接口）"""
        self._case_counter += 1
        method = endpoint.get("method", "GET").upper()
        summary = endpoint.get("summary", endpoint.get("description", ""))
        name = f"{method} {endpoint.get('path', '')} {name_suffix}".strip()

        return APITestCase(
            case_id=f"API-{self._case_counter:04d}",
            name=name,
            priority=endpoint.get("priority", priority),
            api_endpoint=endpoint.get("path", ""),
            method=method,
            chain_group=chain_group,
            tags=endpoint.get("tags", []),
        )
