"""
OpenAPI 文档自动解析模块
========================
支持 OpenAPI 3.0/3.1 和 Swagger 2.0 规范的自动解析，
提取端点、参数、请求体、响应定义等信息，
为 S3 用例自动生成提供结构化数据输入。

专利点：
- 基于语义的 CRUD 自动链路识别（从 OpenAPI 定义自动推导资源操作关系）
- 参数依赖图自动构建（从请求/响应 schema 推断参数间引用关系）
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Optional

import yaml


# ─── 数据模型 ───────────────────────────────────────────────

class ParameterLocation(str, Enum):
    """参数位置"""
    QUERY = "query"
    HEADER = "header"
    PATH = "path"
    COOKIE = "cookie"


class HTTPMethod(str, Enum):
    GET = "GET"
    POST = "POST"
    PUT = "PUT"
    PATCH = "PATCH"
    DELETE = "DELETE"
    OPTIONS = "OPTIONS"
    HEAD = "HEAD"


class CRUDOperation(str, Enum):
    """CRUD 操作类型（语义推断）"""
    CREATE = "CREATE"
    READ = "READ"
    UPDATE = "UPDATE"
    DELETE = "DELETE"
    LIST = "LIST"
    UNKNOWN = "UNKNOWN"


@dataclass
class ParameterInfo:
    """参数信息"""
    name: str
    location: ParameterLocation
    required: bool = False
    data_type: str = "string"
    description: str = ""
    default: Any = None
    enum_values: list[str] = field(default_factory=list)
    example: Any = None
    # 如果是 $ref 引用，记录引用路径
    ref_path: str = ""


@dataclass
class RequestBodyInfo:
    """请求体信息"""
    content_type: str = "application/json"
    required: bool = True
    schema_dict: dict[str, Any] = field(default_factory=dict)
    description: str = ""
    # 解析后的字段列表
    fields: list[ParameterInfo] = field(default_factory=list)


@dataclass
class ResponseInfo:
    """响应信息"""
    status_code: str = "200"
    description: str = ""
    content_type: str = "application/json"
    schema_dict: dict[str, Any] = field(default_factory=dict)
    # 可从响应中提取的字段（用于后续请求的参数依赖）
    extractable_fields: list[str] = field(default_factory=list)


@dataclass
class EndpointInfo:
    """API 端点信息"""
    path: str
    method: HTTPMethod
    operation_id: str = ""
    summary: str = ""
    description: str = ""
    tags: list[str] = field(default_factory=list)
    parameters: list[ParameterInfo] = field(default_factory=list)
    request_body: Optional[RequestBodyInfo] = None
    responses: list[ResponseInfo] = field(default_factory=list)
    # 语义推断
    crud_type: CRUDOperation = CRUDOperation.UNKNOWN
    resource_name: str = ""
    # 安全要求
    security_requirements: list[dict[str, list[str]]] = field(default_factory=list)
    # 是否已废弃
    deprecated: bool = False


@dataclass
class SecurityScheme:
    """安全方案定义"""
    name: str
    scheme_type: str  # http, apiKey, oauth2, openIdConnect
    description: str = ""
    # http scheme
    http_scheme: str = ""  # bearer, basic 等
    # apiKey
    api_key_in: str = ""  # header, query, cookie
    api_key_name: str = ""  # 参数名
    # oauth2 flows
    flows: dict[str, Any] = field(default_factory=dict)


@dataclass
class ServerInfo:
    """服务器信息"""
    url: str
    description: str = ""
    variables: dict[str, Any] = field(default_factory=dict)


@dataclass
class OpenAPIParseResult:
    """解析结果"""
    title: str = ""
    version: str = ""
    openapi_version: str = ""
    description: str = ""
    servers: list[ServerInfo] = field(default_factory=list)
    endpoints: list[EndpointInfo] = field(default_factory=list)
    security_schemes: list[SecurityScheme] = field(default_factory=list)
    # 资源 CRUD 链路映射: resource_name -> {CRUDOperation -> EndpointInfo}
    crud_map: dict[str, dict[CRUDOperation, EndpointInfo]] = field(default_factory=dict)
    # 参数依赖图: endpoint.operation_id -> 依赖的 operation_id 列表
    dependency_graph: dict[str, list[str]] = field(default_factory=dict)
    # 解析时的警告
    warnings: list[str] = field(default_factory=list)
    # 解析统计
    total_endpoints: int = 0
    crud_coverage: float = 0.0  # 资源的 CRUD 完备度 0~1


# ─── 解析器 ─────────────────────────────────────────────────

class OpenAPIParser:
    """
    OpenAPI 文档自动解析器
    
    支持：
    - OpenAPI 3.0 / 3.1
    - Swagger 2.0（自动升级转换）
    - 本地文件（YAML/JSON）和 URL
    - $ref 引用解析
    - CRUD 语义推断
    - 参数依赖图自动构建
    """

    def __init__(self) -> None:
        self._raw_spec: dict[str, Any] = {}
        self._components: dict[str, Any] = {}
        self._definitions: dict[str, Any] = {}  # Swagger 2.0

    # ── 公开接口 ──

    def parse_file(self, file_path: str | Path) -> OpenAPIParseResult:
        """从本地文件解析 OpenAPI 文档"""
        path = Path(file_path)
        if not path.exists():
            raise FileNotFoundError(f"OpenAPI 文档不存在: {file_path}")

        content = path.read_text(encoding="utf-8")
        if path.suffix in (".yaml", ".yml"):
            spec = yaml.safe_load(content)
        elif path.suffix == ".json":
            spec = json.loads(content)
        else:
            # 尝试两种格式
            try:
                spec = yaml.safe_load(content)
            except yaml.YAMLError:
                spec = json.loads(content)

        return self._parse_spec(spec)

    def parse_dict(self, spec: dict[str, Any]) -> OpenAPIParseResult:
        """从字典解析 OpenAPI 文档"""
        return self._parse_spec(spec)

    def parse_json(self, json_str: str) -> OpenAPIParseResult:
        """从 JSON 字符串解析"""
        return self._parse_spec(json.loads(json_str))

    def parse_yaml(self, yaml_str: str) -> OpenAPIParseResult:
        """从 YAML 字符串解析"""
        return self._parse_spec(yaml.safe_load(yaml_str))

    def parse_url(self, url: str, timeout: int = 10) -> OpenAPIParseResult:
        """从 URL 远程获取并解析 OpenAPI 文档
        
        支持自动探测以下路径：
        - {base_url}/openapi.json
        - {base_url}/swagger.json
        - {base_url}/api/schema
        """
        import urllib.request
        import urllib.error
        
        candidates = [url]
        # 如果 url 不以 .json/.yaml/.yml 结尾，自动探测常见路径
        if not any(url.endswith(ext) for ext in (".json", ".yaml", ".yml")):
            candidates = [
                f"{url.rstrip('/')}/openapi.json",
                f"{url.rstrip('/')}/swagger.json",
                f"{url.rstrip('/')}/api/schema",
            ]
        
        last_error = None
        for candidate_url in candidates:
            try:
                req = urllib.request.Request(
                    candidate_url,
                    headers={"Accept": "application/json, application/vnd.oai.openapi+json"},
                )
                with urllib.request.urlopen(req, timeout=timeout) as resp:
                    content = resp.read().decode("utf-8")
                    try:
                        spec = json.loads(content)
                    except json.JSONDecodeError:
                        spec = yaml.safe_load(content)
                    
                    return self._parse_spec(spec)
            except (urllib.error.URLError, urllib.error.HTTPError, Exception) as e:
                last_error = e
                continue
        
        raise ConnectionError(
            f"无法从以下 URL 获取 OpenAPI 文档: {candidates}\n"
            f"最后错误: {last_error}"
        )

    # ── 内部解析逻辑 ──

    def _parse_spec(self, spec: dict[str, Any]) -> OpenAPIParseResult:
        """核心解析逻辑"""
        self._raw_spec = spec

        # 检测版本
        openapi_version = spec.get("openapi", spec.get("swagger", ""))
        is_swagger2 = openapi_version.startswith("2")

        if is_swagger2:
            spec = self._upgrade_swagger2(spec)
            openapi_version = spec.get("openapi", "3.0.0")

        # 缓存组件/定义
        self._components = spec.get("components", {}).get("schemas", {})
        self._definitions = spec.get("definitions", {})

        result = OpenAPIParseResult()
        result.openapi_version = openapi_version

        # 基本信息
        info = spec.get("info", {})
        result.title = info.get("title", "Unknown API")
        result.version = info.get("version", "0.0.0")
        result.description = info.get("description", "")

        # 服务器
        for server in spec.get("servers", []):
            result.servers.append(ServerInfo(
                url=server.get("url", ""),
                description=server.get("description", ""),
                variables=server.get("variables", {}),
            ))

        # 安全方案
        security_schemes = (
            spec.get("components", {})
            .get("securitySchemes", {})
        )
        for name, scheme_def in security_schemes.items():
            result.security_schemes.append(self._parse_security_scheme(name, scheme_def))

        # 端点解析
        paths = spec.get("paths", {})
        for path, path_item in paths.items():
            if not isinstance(path_item, dict):
                continue
            # 路径级参数
            path_level_params = self._parse_parameters(path_item.get("parameters", []))

            for method_name in ("get", "post", "put", "patch", "delete", "options", "head"):
                operation = path_item.get(method_name)
                if operation is None:
                    continue
                if not isinstance(operation, dict):
                    continue

                endpoint = self._parse_endpoint(
                    path=path,
                    method_name=method_name,
                    operation=operation,
                    path_level_params=path_level_params,
                )
                result.endpoints.append(endpoint)

        # 后处理：CRUD 语义推断
        self._infer_crud_semantics(result)

        # 后处理：构建参数依赖图
        self._build_dependency_graph(result)

        # 统计
        result.total_endpoints = len(result.endpoints)
        if result.crud_map:
            total_possible = len(result.crud_map) * 4  # 每个资源最多4个CRUD
            total_actual = sum(
                len(ops) for ops in result.crud_map.values()
            )
            result.crud_coverage = total_actual / total_possible if total_possible > 0 else 0.0

        return result

    def _parse_endpoint(
        self,
        path: str,
        method_name: str,
        operation: dict[str, Any],
        path_level_params: list[ParameterInfo],
    ) -> EndpointInfo:
        """解析单个端点操作"""
        method = HTTPMethod(method_name.upper())

        endpoint = EndpointInfo(
            path=path,
            method=method,
            operation_id=operation.get("operationId", f"{method_name}_{path}"),
            summary=operation.get("summary", ""),
            description=operation.get("description", ""),
            tags=operation.get("tags", []),
            deprecated=operation.get("deprecated", False),
            security_requirements=operation.get("security", []),
        )

        # 合并路径级和操作级参数
        operation_params = self._parse_parameters(operation.get("parameters", []))
        seen = {(p.name, p.location) for p in path_level_params}
        endpoint.parameters = list(path_level_params)
        for p in operation_params:
            if (p.name, p.location) not in seen:
                endpoint.parameters.append(p)

        # 请求体
        request_body = operation.get("requestBody")
        if request_body:
            endpoint.request_body = self._parse_request_body(request_body)

        # 响应
        for status_code, response_def in operation.get("responses", {}).items():
            if not isinstance(response_def, dict):
                continue
            endpoint.responses.append(self._parse_response(str(status_code), response_def))

        return endpoint

    def _parse_parameters(self, params: list[dict[str, Any]]) -> list[ParameterInfo]:
        """解析参数列表"""
        result: list[ParameterInfo] = []
        for param_def in params:
            # 处理 $ref
            param_def = self._resolve_ref(param_def)
            if not isinstance(param_def, dict):
                continue

            location_str = param_def.get("in", "query")
            try:
                location = ParameterLocation(location_str)
            except ValueError:
                location = ParameterLocation.QUERY

            schema = param_def.get("schema", param_def)  # Swagger 2.0 可能直接在 param 上

            param = ParameterInfo(
                name=param_def.get("name", ""),
                location=location,
                required=param_def.get("required", location == ParameterLocation.PATH),
                data_type=self._get_type_from_schema(schema),
                description=param_def.get("description", ""),
                default=schema.get("default"),
                enum_values=schema.get("enum", []),
                example=param_def.get("example") or schema.get("example"),
            )
            result.append(param)

        return result

    def _parse_request_body(self, rb_def: dict[str, Any]) -> RequestBodyInfo:
        """解析请求体"""
        rb_def = self._resolve_ref(rb_def)
        content = rb_def.get("content", {})

        rb = RequestBodyInfo(
            required=rb_def.get("required", True),
            description=rb_def.get("description", ""),
        )

        for content_type, media_type in content.items():
            rb.content_type = content_type
            schema = media_type.get("schema", {})
            schema = self._resolve_ref(schema)
            rb.schema_dict = schema
            # 解析字段
            rb.fields = self._extract_fields_from_schema(schema)
            break  # 取第一个 content_type

        return rb

    def _parse_response(self, status_code: str, resp_def: dict[str, Any]) -> ResponseInfo:
        """解析响应"""
        resp_def = self._resolve_ref(resp_def)
        content = resp_def.get("content", {})

        resp = ResponseInfo(
            status_code=status_code,
            description=resp_def.get("description", ""),
        )

        for content_type, media_type in content.items():
            resp.content_type = content_type
            schema = media_type.get("schema", {})
            schema = self._resolve_ref(schema)
            resp.schema_dict = schema
            # 提取可提取字段
            resp.extractable_fields = self._extract_top_level_fields(schema)
            break

        return resp

    def _parse_security_scheme(self, name: str, scheme_def: dict[str, Any]) -> SecurityScheme:
        """解析安全方案"""
        scheme_def = self._resolve_ref(scheme_def)
        return SecurityScheme(
            name=name,
            scheme_type=scheme_def.get("type", ""),
            description=scheme_def.get("description", ""),
            http_scheme=scheme_def.get("scheme", ""),
            api_key_in=scheme_def.get("in", ""),
            api_key_name=scheme_def.get("name", ""),
            flows=scheme_def.get("flows", {}),
        )

    # ── $ref 引用解析 ──

    def _resolve_ref(self, obj: Any) -> Any:
        """解析 $ref 引用"""
        if not isinstance(obj, dict):
            return obj

        ref = obj.get("$ref")
        if not ref:
            return obj

        # 支持: #/components/schemas/X, #/definitions/X, #/paths/X
        parts = ref.lstrip("#/").split("/")
        current: Any = self._raw_spec
        for part in parts:
            if isinstance(current, dict):
                current = current.get(part, {})
            else:
                return obj  # 解析失败，返回原对象

        if isinstance(current, dict) and len(current) > 0:
            return current
        return obj

    # ── Schema 字段提取 ──

    def _extract_fields_from_schema(
        self, schema: dict[str, Any], prefix: str = ""
    ) -> list[ParameterInfo]:
        """从 JSON Schema 提取字段列表（递归）"""
        fields: list[ParameterInfo] = []
        schema = self._resolve_ref(schema)

        schema_type = schema.get("type", "object")

        if schema_type == "object":
            properties = schema.get("properties", {})
            required_fields = set(schema.get("required", []))

            for prop_name, prop_schema in properties.items():
                prop_schema = self._resolve_ref(prop_schema)
                full_name = f"{prefix}.{prop_name}" if prefix else prop_name

                fields.append(ParameterInfo(
                    name=full_name,
                    location=ParameterLocation.QUERY,  # 请求体字段标记
                    required=prop_name in required_fields,
                    data_type=self._get_type_from_schema(prop_schema),
                    description=prop_schema.get("description", ""),
                    default=prop_schema.get("default"),
                    enum_values=prop_schema.get("enum", []),
                    example=prop_schema.get("example"),
                ))

                # 递归嵌套对象（限制深度）
                if prop_schema.get("type") == "object" and not prefix.count(".") >= 2:
                    fields.extend(
                        self._extract_fields_from_schema(prop_schema, full_name)
                    )

        elif schema_type == "array":
            items = self._resolve_ref(schema.get("items", {}))
            if items.get("type") == "object":
                fields.extend(
                    self._extract_fields_from_schema(items, f"{prefix}[]")
                )

        return fields

    def _extract_top_level_fields(self, schema: dict[str, Any]) -> list[str]:
        """提取响应中可用于后续请求的顶层字段名"""
        schema = self._resolve_ref(schema)
        fields: list[str] = []

        if schema.get("type") == "object":
            properties = schema.get("properties", {})
            for prop_name, prop_schema in properties.items():
                prop_schema = self._resolve_ref(prop_schema)
                # 常见的 ID 类字段和可引用字段
                if prop_name.endswith("_id") or prop_name.endswith("Id"):
                    fields.append(prop_name)
                elif prop_name in ("id", "uuid", "code", "token", "key"):
                    fields.append(prop_name)
                elif prop_schema.get("type") in ("string", "integer") and prop_name not in ("message", "msg", "error"):
                    fields.append(prop_name)

        # 嵌套在 data 字段下
        data_schema = schema.get("properties", {}).get("data", {})
        data_schema = self._resolve_ref(data_schema)
        if isinstance(data_schema, dict) and data_schema.get("type") == "object":
            for prop_name, prop_schema in data_schema.get("properties", {}).items():
                prop_schema = self._resolve_ref(prop_schema)
                if prop_name.endswith("_id") or prop_name.endswith("Id") or prop_name in ("id", "uuid"):
                    fields.append(f"data.{prop_name}")

        return fields

    @staticmethod
    def _get_type_from_schema(schema: dict[str, Any]) -> str:
        """从 schema 获取类型字符串"""
        if not isinstance(schema, dict):
            return "string"
        t = schema.get("type", "string")
        fmt = schema.get("format", "")
        if fmt:
            return f"{t}({fmt})"
        return t

    # ── CRUD 语义推断 ──

    def _infer_crud_semantics(self, result: OpenAPIParseResult) -> None:
        """
        从端点路径和 HTTP 方法推断 CRUD 操作类型和资源名
        
        规则：
        - POST /resources → CREATE
        - GET /resources → LIST
        - GET /resources/{id} → READ
        - PUT/PATCH /resources/{id} → UPDATE
        - DELETE /resources/{id} → DELETE
        """
        for endpoint in result.endpoints:
            crud, resource = self._classify_crud(endpoint)
            endpoint.crud_type = crud
            endpoint.resource_name = resource

        # 构建 CRUD 映射
        for endpoint in result.endpoints:
            if endpoint.resource_name and endpoint.crud_type != CRUDOperation.UNKNOWN:
                if endpoint.resource_name not in result.crud_map:
                    result.crud_map[endpoint.resource_name] = {}
                result.crud_map[endpoint.resource_name][endpoint.crud_type] = endpoint

    @staticmethod
    def _classify_crud(endpoint: EndpointInfo) -> tuple[CRUDOperation, str]:
        """分类端点的 CRUD 类型和资源名"""
        path = endpoint.path
        method = endpoint.method

        # 提取资源名：取路径中非参数段的最后一段
        segments = [s for s in path.strip("/").split("/") if not s.startswith("{")]
        resource = segments[-1] if segments else ""

        # 路径以 {id} 结尾说明是单个资源操作
        path_ends_with_param = path.rstrip("/").split("/")[-1].startswith("{")

        if method == HTTPMethod.POST and not path_ends_with_param:
            return CRUDOperation.CREATE, resource
        elif method == HTTPMethod.GET and path_ends_with_param:
            return CRUDOperation.READ, resource
        elif method == HTTPMethod.GET and not path_ends_with_param:
            return CRUDOperation.LIST, resource
        elif method in (HTTPMethod.PUT, HTTPMethod.PATCH) and path_ends_with_param:
            return CRUDOperation.UPDATE, resource
        elif method == HTTPMethod.DELETE and path_ends_with_param:
            return CRUDOperation.DELETE, resource
        else:
            return CRUDOperation.UNKNOWN, resource

    # ── 参数依赖图构建 ──

    def _build_dependency_graph(self, result: OpenAPIParseResult) -> None:
        """
        构建端点间的参数依赖图
        
        规则：
        - 如果端点 B 的路径参数 {id} 出现在端点 A 的响应 extractable_fields 中，
          则 B 依赖于 A（需要先调 A 拿 id，再调 B）
        - 如果端点 B 的请求体字段引用了端点 A 的响应字段，也建立依赖
        """
        # 建立 operation_id -> endpoint 映射
        op_map: dict[str, EndpointInfo] = {}
        for ep in result.endpoints:
            if ep.operation_id:
                op_map[ep.operation_id] = ep

        # 建立资源级别的依赖：CREATE 产出的 id 被 READ/UPDATE/DELETE 消费
        for resource, crud_ops in result.crud_map.items():
            create_ep = crud_ops.get(CRUDOperation.CREATE)
            if create_ep:
                # CREATE 之后的操作依赖 CREATE 产出的 ID
                for crud_type in (CRUDOperation.READ, CRUDOperation.UPDATE, CRUDOperation.DELETE):
                    dep_ep = crud_ops.get(crud_type)
                    if dep_ep and dep_ep.operation_id != create_ep.operation_id:
                        deps = result.dependency_graph.setdefault(dep_ep.operation_id, [])
                        if create_ep.operation_id not in deps:
                            deps.append(create_ep.operation_id)

        # 从路径参数和响应字段的交叉引用
        for ep in result.endpoints:
            # 提取路径中的参数名
            path_params = re.findall(r'\{(\w+)\}', ep.path)
            if not path_params:
                continue

            # 寻找哪个端点的响应能提供这些参数
            for other_ep in result.endpoints:
                if other_ep.operation_id == ep.operation_id:
                    continue
                for resp in other_ep.responses:
                    for field_name in resp.extractable_fields:
                        # 去掉前缀匹配
                        short_name = field_name.split(".")[-1]
                        for param_name in path_params:
                            if self._names_match(param_name, short_name, other_ep.resource_name):
                                deps = result.dependency_graph.setdefault(ep.operation_id, [])
                                if other_ep.operation_id not in deps:
                                    deps.append(other_ep.operation_id)

    @staticmethod
    def _names_match(param_name: str, field_name: str, resource_name: str) -> bool:
        """判断参数名和字段名是否匹配"""
        # 精确匹配
        if param_name == field_name:
            return True
        # id <-> {resource}_id
        if param_name == "id" and field_name == f"{resource_name}_id":
            return True
        if field_name == "id" and param_name == f"{resource_name}_id":
            return True
        # {resource}Id <-> {resource}_id
        if param_name == f"{resource_name}Id" and field_name == f"{resource_name}_id":
            return True
        return False

    # ── Swagger 2.0 升级 ──

    @staticmethod
    def _upgrade_swagger2(spec: dict[str, Any]) -> dict[str, Any]:
        """将 Swagger 2.0 规范升级为 OpenAPI 3.0 结构"""
        upgraded = dict(spec)
        upgraded["openapi"] = "3.0.0"

        # 移除 swagger 字段
        upgraded.pop("swagger", None)

        # host + basePath → servers
        host = spec.get("host", "localhost")
        base_path = spec.get("basePath", "/")
        schemes = spec.get("schemes", ["http"])
        upgraded["servers"] = [
            {"url": f"{scheme}://{host}{base_path}"} for scheme in schemes
        ]
        upgraded.pop("host", None)
        upgraded.pop("basePath", None)
        upgraded.pop("schemes", None)

        # securityDefinitions → components.securitySchemes
        sec_defs = spec.get("securityDefinitions", {})
        if sec_defs:
            upgraded.setdefault("components", {})["securitySchemes"] = sec_defs
        upgraded.pop("securityDefinitions", None)

        # definitions → components.schemas
        definitions = spec.get("definitions", {})
        if definitions:
            upgraded.setdefault("components", {})["schemas"] = definitions
        upgraded.pop("definitions", None)

        # 路径内的 body/form 参数 → requestBody
        paths = upgraded.get("paths", {})
        for path, path_item in paths.items():
            if not isinstance(path_item, dict):
                continue
            for method in ("get", "post", "put", "patch", "delete"):
                operation = path_item.get(method)
                if not isinstance(operation, dict):
                    continue

                body_params = []
                other_params = []
                for p in operation.get("parameters", []):
                    if p.get("in") == "body":
                        body_params.append(p)
                    else:
                        other_params.append(p)

                if body_params:
                    body = body_params[0]
                    request_body = {
                        "required": body.get("required", False),
                        "content": {
                            "application/json": {
                                "schema": body.get("schema", {})
                            }
                        }
                    }
                    if body.get("description"):
                        request_body["description"] = body["description"]
                    operation["requestBody"] = request_body
                    operation["parameters"] = other_params

        return upgraded
