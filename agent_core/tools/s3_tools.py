"""
S3 - 用例生成工具集
==================
将 S3 阶段的 6 个模块封装为 BaseTool 子类

工具列表：
- parse_openapi: 解析 OpenAPI/Swagger 文档
- generate_api_cases: 从 OpenAPI 解析结果生成 API 测试用例
- generate_ui_cases: 从需求或页面规格生成 UI 测试用例
- generate_perf_cases: 从 API 端点生成性能测试场景
- generate_security_cases: 生成安全检测项
- validate_cases: 校验用例集合的完整性和一致性
"""

from typing import Any, Optional

from .base import BaseTool, ToolResult


def _import_s3():
    from skills.s3_case_generation import (
        APICaseGenerator, UICaseGenerator, PerfCaseGenerator,
        SecurityCaseGenerator, CaseValidator, OpenAPIParser,
    )
    return APICaseGenerator, UICaseGenerator, PerfCaseGenerator, SecurityCaseGenerator, CaseValidator, OpenAPIParser


class ParseOpenAPITool(BaseTool):
    """解析 OpenAPI/Swagger 文档"""
    
    name = "s3_parse_openapi"
    description = (
        "解析 OpenAPI 3.0/3.1 或 Swagger 2.0 文档，提取端点、参数、请求体、响应等信息。"
        "无参数时自动从 base_url 探测 /openapi.json。"
        "【重要】如果配置文件的 api_doc_type 为 'markdown' 或 api_doc_url 为本地文件路径，"
        "说明系统不暴露 OpenAPI 文档，此工具将直接返回失败。"
        "请改用 s3_generate_api_cases 并传入 endpoints 参数直接生成用例。"
    )
    parameters = {
        "type": "object",
        "properties": {
            "file_path": {
                "type": "string",
                "description": "OpenAPI/Swagger 文档文件路径"
            },
            "spec_dict": {
                "type": "object",
                "description": "直接传入的 OpenAPI spec 字典（与 file_path 二选一）"
            },
            "base_url": {
                "type": "string",
                "description": "目标系统 URL，无 file_path/spec_dict 时自动探测 /openapi.json（由依赖注入自动填充）"
            },
            "api_doc_type": {
                "type": "string",
                "description": "文档类型（由依赖注入填充）：openapi / markdown / none"
            }
        },
        "required": []
    }
    
    def execute(self, **kwargs) -> ToolResult:
        try:
            import re, os as _os
            *_, OpenAPIParser = _import_s3()
            parser = OpenAPIParser()

            file_path = kwargs.get("file_path", "")
            spec_dict = kwargs.get("spec_dict")
            base_url = kwargs.get("base_url", "")
            api_doc_type = kwargs.get("api_doc_type", "")
            api_doc_url = kwargs.get("api_doc_url", "")

            # 如果文档类型是 markdown，尝试从 api_doc_url 解析出端点列表
            if api_doc_type == "markdown" or (
                file_path and not file_path.lower().endswith((".json", ".yaml", ".yml"))
            ):
                # 尝试从本地文件读取并解析 endpoints
                endpoints = []
                doc_source = api_doc_url or file_path
                if doc_source and _os.path.exists(doc_source):
                    try:
                        with open(doc_source, "r", encoding="utf-8") as f:
                            md_text = f.read()
                        # 匹配 "**接口路径**：`/api/xxx/`" 格式
                        paths = re.findall(r'\*\*接口路径\*\*：`([^`]+)`', md_text)
                        # 去重 + 标准化（去掉 {id} 等路径参数）
                        seen = set()
                        for p in paths:
                            p = re.sub(r'\{[^}]+\}', '{id}', p)  # /devices/{id}/ → /devices/{id}/
                            if p not in seen:
                                seen.add(p)
                                endpoints.append(p)
                    except Exception:
                        endpoints = []
                else:
                    endpoints = []

                if endpoints:
                    return ToolResult(
                        success=True,
                        data={"endpoint_count": len(endpoints), "endpoints": endpoints[:50]},
                        summary=f"Markdown 文档解析完成: {len(endpoints)} 个端点（OpenAPI 格式不可用，已直接提取端点）"
                    )
                else:
                    # 无法解析 endpoints，返回提示
                    return ToolResult(
                        success=False,
                        error=(
                            f"目标系统使用 Markdown 格式接口文档（非 OpenAPI），"
                            f"从 {api_doc_url or file_path} 解析出 {len(endpoints)} 个端点。"
                            f"请直接使用 s3_generate_api_cases 工具，"
                            f"传入 endpoints 参数来生成测试用例。"
                        ),
                        data={"endpoint_count": len(endpoints)}
                    )

            if file_path:
                result = parser.parse_file(file_path)
            elif spec_dict:
                result = parser.parse_dict(spec_dict)
            elif base_url:
                result = parser.parse_url(base_url)
            else:
                return ToolResult(success=False, error="必须提供 file_path、spec_dict 或 base_url（用于自动探测）")
            
            endpoint_count = len(result.endpoints) if hasattr(result, 'endpoints') else 0
            crud_links = len(result.crud_map) if hasattr(result, 'crud_map') else 0
            
            return ToolResult(
                success=True,
                data={"endpoint_count": endpoint_count, "crud_links": crud_links},
                summary=f"OpenAPI 解析完成: {endpoint_count} 个端点, {crud_links} 个 CRUD 链路"
            )
        except Exception as e:
            return ToolResult(success=False, error=f"OpenAPI 解析失败: {e}")


class GenerateAPICasesTool(BaseTool):
    """生成 API 测试用例"""
    
    name = "s3_generate_api_cases"
    description = "从 API 端点列表直接生成测试用例，支持 CRUD 链路编排和参数依赖注入。endpoints 支持字符串数组如 [\"/api/users\"] 或对象数组如 [{\"path\":\"/api/users\",\"method\":\"GET\"}]"
    parameters = {
        "type": "object",
        "properties": {
            "openapi_result": {
                "type": "object",
                "description": "OpenAPI 解析结果（由 s3_parse_openapi 产出）"
            },
            "endpoints": {
                "type": "array",
                "description": "API 端点列表（手动指定，与 openapi_result 二选一）"
            }
        },
        "required": []
    }
    
    def execute(self, **kwargs) -> ToolResult:
        try:
            APICaseGenerator, *_, OpenAPIParser = _import_s3()
            generator = APICaseGenerator()
            
            openapi_result = kwargs.get("openapi_result")
            endpoints = kwargs.get("endpoints")
            
            if openapi_result:
                # 处理 Markdown 解析返回的 endpoints（s3_parse_openapi 的 Markdown fallback）
                if isinstance(openapi_result, dict) and "endpoints" in openapi_result:
                    endpoints_list = openapi_result.get("endpoints", [])
                    normalized = []
                    for ep in endpoints_list:
                        if isinstance(ep, str):
                            normalized.append({"path": ep, "method": "GET"})
                        elif isinstance(ep, dict):
                            normalized.append(ep)
                        else:
                            normalized.append({"path": str(ep), "method": "GET"})
                    cases = generator.generate_from_endpoints(normalized)
                else:
                    cases = generator.generate_from_openapi(openapi_result)
            elif endpoints:
                # 兼容 LLM 传入的多种格式：
                # - 字符串数组: ["/api/devices", "/api/users"]
                # - dict 数组: [{"path": "/api/devices", "method": "GET"}, ...]
                normalized = []
                for ep in endpoints:
                    if isinstance(ep, str):
                        normalized.append({"path": ep, "method": "GET"})
                    elif isinstance(ep, dict):
                        normalized.append(ep)
                    else:
                        normalized.append({"path": str(ep), "method": "GET"})
                cases = generator.generate_from_endpoints(normalized)
            else:
                return ToolResult(success=False, error="必须提供 openapi_result 或 endpoints")
            
            count = len(cases) if cases else 0
            crud_count = sum(1 for c in cases if hasattr(c, 'is_crud_chain') and c.is_crud_chain) if cases else 0
            
            return ToolResult(
                success=True,
                data={"total_cases": count, "crud_chain_cases": crud_count},
                summary=f"API 用例生成完成: {count} 条（含 {crud_count} 条 CRUD 链路用例）"
            )
        except Exception as e:
            return ToolResult(success=False, error=f"API 用例生成失败: {e}")


class GenerateUICasesTool(BaseTool):
    """生成 UI 测试用例"""
    
    name = "s3_generate_ui_cases"
    description = (
        "从需求、页面规格或 API 端点生成 UI 自动化测试用例，包含定位器和操作步骤。"
        "可以传入 endpoints（URL路径列表或字符串）和 ui_patterns（页面模式）来快速生成用例，"
        "也可以传入 requirements（需求列表）或 page_specs（页面规格）。"
    )
    parameters = {
        "type": "object",
        "properties": {
            "requirements": {
                "type": "array",
                "description": "需求列表（用于需求驱动生成）"
            },
            "page_specs": {
                "type": "array",
                "description": "页面规格列表（用于规格驱动生成）"
            },
            "endpoints": {
                "type": ["array", "string"],
                "description": "API 端点路径列表（字符串数组或 JSON 字符串），自动转换为页面规格"
            },
            "ui_patterns": {
                "type": ["array", "string"],
                "description": "UI 页面模式列表（如 login, dashboard, device_management 等）"
            }
        },
        "required": []
    }
    
    def execute(self, **kwargs) -> ToolResult:
        try:
            _, UICaseGenerator, *_ = _import_s3()
            generator = UICaseGenerator()
            
            requirements = kwargs.get("requirements", [])
            page_specs = kwargs.get("page_specs", [])
            endpoints = kwargs.get("endpoints", [])
            ui_patterns = kwargs.get("ui_patterns", [])
            
            # 解析字符串格式的 endpoints/ui_patterns（LLM 有时传 JSON 字符串）
            import json as _json
            if isinstance(endpoints, str):
                try:
                    endpoints = _json.loads(endpoints)
                except Exception:
                    endpoints = [endpoints] if endpoints.strip() else []
            if isinstance(ui_patterns, str):
                try:
                    ui_patterns = _json.loads(ui_patterns)
                except Exception:
                    ui_patterns = [ui_patterns] if ui_patterns.strip() else []
            
            # 如果传了 endpoints，转成简单 page_specs（不覆盖已有的 page_specs）
            if endpoints and not page_specs:
                page_specs = [
                    {
                        "page": ep if isinstance(ep, str) else ep.get("path", str(ep)),
                        "actions": [{"type": "navigate", "value": ep if isinstance(ep, str) else ep.get("path", str(ep))},
                                    {"type": "assert_visible", "value": "body"}]
                    }
                    for ep in endpoints
                ]
            
            # 如果有 ui_patterns 但没有其他输入，生成基本 page_specs
            if ui_patterns and not page_specs and not requirements:
                page_specs = [
                    {"page": pattern, "actions": [{"type": "navigate", "value": f"/{pattern}"}]}
                    for pattern in ui_patterns
                ]
            
            if page_specs:
                # 兼容 LLM 传入的多种 page_specs 格式：
                # - dict 数组: [{"page": "...", "elements": [...], "actions": [...]}]
                # 其中 actions/elements 可能是字符串列表，需要转为 dict
                normalized = []
                for spec in page_specs:
                    if isinstance(spec, dict):
                        ns = dict(spec)
                        # actions: 字符串 → {"type": "click", "value": str}
                        if isinstance(ns.get("actions"), list):
                            ns["actions"] = [
                                a if isinstance(a, dict) else {"type": "click", "value": str(a)}
                                for a in ns["actions"]
                            ]
                        # elements: 字符串 → {"name": str, "type": "css"}
                        if isinstance(ns.get("elements"), list):
                            ns["elements"] = [
                                e if isinstance(e, dict) else {"name": str(e), "type": "css"}
                                for e in ns["elements"]
                            ]
                        normalized.append(ns)
                    else:
                        normalized.append({"page": str(spec), "actions": []})
                cases = generator.generate_from_page_specs(normalized)
            elif requirements:
                # requirements 同样兼容字符串数组
                norm_reqs = [
                    r if isinstance(r, dict) else {"title": str(r), "related_pages": []}
                    for r in requirements
                ]
                cases = generator.generate_from_requirements(norm_reqs)
            else:
                return ToolResult(success=False, error="必须提供 requirements 或 page_specs")
            
            count = len(cases) if cases else 0
            return ToolResult(
                success=True,
                data={"total_ui_cases": count},
                summary=f"UI 用例生成完成: {count} 条"
            )
        except Exception as e:
            return ToolResult(success=False, error=f"UI 用例生成失败: {e}")


class GeneratePerfCasesTool(BaseTool):
    """生成性能测试场景"""
    
    name = "s3_generate_perf_cases"
    description = "从 API 端点生成性能测试场景，支持基线、负载和压力测试模板"
    parameters = {
        "type": "object",
        "properties": {
            "endpoints": {
                "type": "array",
                "description": "API 端点列表"
            },
            "scenario_types": {
                "type": "array",
                "items": {"type": "string"},
                "description": "场景类型列表: baseline/load/stress",
            },
            "custom_sla": {
                "type": "object",
                "description": "自定义 SLA 配置"
            }
        },
        "required": ["endpoints"]
    }
    
    def execute(self, **kwargs) -> ToolResult:
        try:
            _, _, PerfCaseGenerator, *_ = _import_s3()
            generator = PerfCaseGenerator()
            endpoints = kwargs.get("endpoints", [])
            scenario_types = kwargs.get("scenario_types")
            custom_sla = kwargs.get("custom_sla")
            
            # 兼容 endpoints 为字符串数组
            if endpoints and isinstance(endpoints[0], str):
                endpoints = [{"path": ep, "method": "GET"} for ep in endpoints]
            
            scenarios = generator.generate_from_endpoints(
                endpoints,
                scenario_types=scenario_types,
                custom_sla=custom_sla,
            )
            count = len(scenarios) if scenarios else 0
            
            return ToolResult(
                success=True,
                data={"total_scenarios": count, "endpoints_covered": len(endpoints)},
                summary=f"性能场景生成完成: {count} 个场景"
            )
        except Exception as e:
            return ToolResult(success=False, error=f"性能场景生成失败: {e}")


class GenerateSecurityCasesTool(BaseTool):
    """生成安全检测项"""
    
    name = "s3_generate_security_cases"
    description = "根据关注区域生成安全检测项和 ZAP 基础扫描配置"
    parameters = {
        "type": "object",
        "properties": {
            "focus_areas": {
                "type": "array",
                "items": {"type": "string"},
                "description": "安全关注区域列表（如 idor/price_tampering/sensitive_data）"
            },
            "endpoints": {
                "type": "array",
                "description": "API 端点列表"
            },
            "target_url": {
                "type": "string",
                "description": "目标 URL（用于生成 ZAP 扫描配置）"
            }
        },
        "required": ["focus_areas", "endpoints"]
    }
    
    def execute(self, **kwargs) -> ToolResult:
        try:
            _, _, _, SecurityCaseGenerator, *_ = _import_s3()
            generator = SecurityCaseGenerator()
            focus_areas = kwargs.get("focus_areas", [])
            endpoints = kwargs.get("endpoints", [])
            
            # 兼容 endpoints 为字符串数组
            if endpoints and isinstance(endpoints[0], str):
                endpoints = [{"path": ep, "method": "GET"} for ep in endpoints]
            
            checks = generator.generate_from_focus_areas(focus_areas, endpoints)
            
            # ZAP 扫描配置（可选）
            zap_config = None
            target_url = kwargs.get("target_url", "")
            if target_url:
                zap_config = generator.generate_zap_base_scan(target_url)
            
            count = len(checks) if checks else 0
            return ToolResult(
                success=True,
                data={"total_checks": count, "focus_areas": focus_areas,
                      "zap_scan_ready": zap_config is not None},
                summary=f"安全检测项生成完成: {count} 项"
            )
        except Exception as e:
            return ToolResult(success=False, error=f"安全检测项生成失败: {e}")


class ValidateCasesTool(BaseTool):
    """校验用例集合"""
    
    name = "s3_validate_cases"
    description = "校验用例集合的完整性和一致性，包括需求覆盖、链路闭环和断言完整性"
    parameters = {
        "type": "object",
        "properties": {
            "requirements": {
                "type": "array",
                "description": "需求列表"
            },
            "api_cases": {
                "type": "array",
                "description": "API 测试用例列表"
            },
            "ui_cases": {
                "type": "array",
                "description": "UI 测试用例列表"
            },
            "perf_scenarios": {
                "type": "array",
                "description": "性能测试场景列表"
            },
            "security_checks": {
                "type": "array",
                "description": "安全检测项列表"
            }
        },
        "required": ["requirements"]
    }
    
    def execute(self, **kwargs) -> ToolResult:
        try:
            _, _, _, _, CaseValidator, _ = _import_s3()
            validator = CaseValidator()
            
            result = validator.validate_all(
                requirements=kwargs.get("requirements", []),
                api_cases=kwargs.get("api_cases", []),
                ui_cases=kwargs.get("ui_cases", []),
                perf_scenarios=kwargs.get("perf_scenarios"),
                security_checks=kwargs.get("security_checks"),
            )
            
            is_valid = result.is_valid if hasattr(result, 'is_valid') else True
            issues = len(result.issues) if hasattr(result, 'issues') else 0
            coverage = result.coverage if hasattr(result, 'coverage') else 0
            
            return ToolResult(
                success=True,
                data={"is_valid": is_valid, "issues_count": issues,
                      "requirement_coverage": coverage},
                summary=f"用例校验完成: {'通过' if is_valid else '有问题'}，覆盖率 {coverage}"
            )
        except Exception as e:
            return ToolResult(success=False, error=f"用例校验失败: {e}")


def get_s3_tools() -> list[BaseTool]:
    """获取 S3 阶段所有工具实例"""
    return [
        ParseOpenAPITool(),
        GenerateAPICasesTool(),
        GenerateUICasesTool(),
        GeneratePerfCasesTool(),
        GenerateSecurityCasesTool(),
        ValidateCasesTool(),
    ]
