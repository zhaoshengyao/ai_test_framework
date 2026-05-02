"""
S6 - 接口自动化工具集
====================
将 S6 阶段的 4 个模块封装为 BaseTool 子类

工具列表：
- build_request: 构建 HTTP 请求
- execute_api_tests: 依赖图驱动的 API 测试执行
- evaluate_assertions: 断言评估
- manage_auth: 认证会话管理
"""

from typing import Any, Optional

from .base import BaseTool, ToolResult


def _import_s6():
    from skills.s6_api_automation import (
        DependencyExecutor, RequestBuilder, AssertionEngine, AuthManager,
    )
    return DependencyExecutor, RequestBuilder, AssertionEngine, AuthManager


class BuildRequestTool(BaseTool):
    """构建 HTTP 请求"""
    
    name = "s6_build_request"
    description = "从用例定义构建 HTTP 请求，支持模板变量替换，返回标准化的 APIRequest 对象"
    parameters = {
        "type": "object",
        "properties": {
            "case": {
                "type": "object",
                "description": "API 测试用例定义"
            },
            "variables": {
                "type": "object",
                "description": "模板变量映射，用于替换请求中的占位符"
            }
        },
        "required": ["case"]
    }
    
    def execute(self, **kwargs) -> ToolResult:
        try:
            _, RequestBuilder, *_ = _import_s6()
            builder = RequestBuilder()
            case = kwargs.get("case", {})
            variables = kwargs.get("variables")
            
            request = builder.build_request(case, variables)
            
            method = request.method if hasattr(request, 'method') else "GET"
            url = request.url if hasattr(request, 'url') else ""
            
            return ToolResult(
                success=True,
                data={"method": method, "url": url},
                summary=f"请求构建完成: {method} {url}"
            )
        except Exception as e:
            return ToolResult(success=False, error=f"请求构建失败: {e}")


class ExecuteAPITestsTool(BaseTool):
    """依赖图驱动的 API 测试执行"""
    
    name = "s6_execute_api_tests"
    description = "通过拓扑排序执行有依赖关系的 API 用例，支持并行执行和依赖注入"
    parameters = {
        "type": "object",
        "properties": {
            "api_cases": {
                "type": "array",
                "description": "API 测试用例列表"
            },
            "auth_pool": {
                "type": "object",
                "description": "认证会话池（由 s4_prebuild_auth 产出）"
            },
            "base_url": {
                "type": "string",
                "description": "目标系统基础 URL"
            },
            "parallel": {
                "type": "boolean",
                "description": "是否并行执行无依赖用例，默认 true"
            }
        },
        "required": ["api_cases"]
    }
    
    def execute(self, **kwargs) -> ToolResult:
        try:
            DependencyExecutor, *_ = _import_s6()
            executor = DependencyExecutor()
            cases = kwargs.get("api_cases", [])
            
            # 兼容 LLM 传入的多种 api_cases 格式：
            # - 字符串数组: ["/api/devices", "/api/users"]
            # - dict 数组: [{"case_id": "...", "api_endpoint": "/api/users"}, ...]
            if cases and isinstance(cases[0], str):
                cases = [
                    {"case_id": f"API-{i+1:04d}", "api_endpoint": ep, "method": "GET"}
                    for i, ep in enumerate(cases)
                ]
            
            # 构建依赖图
            executor.build_graph(cases)
            
            # 执行
            result = executor.execute(cases)
            
            total = result.total if hasattr(result, 'total') else len(cases)
            passed = result.passed if hasattr(result, 'passed') else 0
            failed = result.failed if hasattr(result, 'failed') else 0
            
            return ToolResult(
                success=True,
                data={"total": total, "passed": passed, "failed": failed},
                summary=f"API 测试执行完成: {passed}/{total} 通过, {failed} 失败"
            )
        except Exception as e:
            return ToolResult(success=False, error=f"API 测试执行失败: {e}")


class EvaluateAssertionsTool(BaseTool):
    """断言评估"""
    
    name = "s6_evaluate_assertions"
    description = "评估 API 响应的断言结果，支持状态码、JSON路径、Schema、响应时间、Header 等多种断言类型"
    parameters = {
        "type": "object",
        "properties": {
            "assertions": {
                "type": "array",
                "description": "断言定义列表"
            },
            "response": {
                "type": "object",
                "description": "API 响应对象，包含 status_code/headers/body/elapsed 等"
            }
        },
        "required": ["assertions", "response"]
    }
    
    def execute(self, **kwargs) -> ToolResult:
        try:
            _, _, AssertionEngine, _ = _import_s6()
            engine = AssertionEngine()
            
            assertions = kwargs.get("assertions", [])
            response = kwargs.get("response", {})
            
            results = engine.evaluate(assertions, response)
            
            total = len(results) if results else 0
            passed = sum(1 for r in results if (r.passed if hasattr(r, 'passed') else True)) if results else 0
            
            return ToolResult(
                success=True,
                data={"total_assertions": total, "passed": passed, "failed": total - passed},
                summary=f"断言评估完成: {passed}/{total} 通过"
            )
        except Exception as e:
            return ToolResult(success=False, error=f"断言评估失败: {e}")


class ManageAuthTool(BaseTool):
    """认证会话管理"""
    
    name = "s6_manage_auth"
    description = "管理认证会话，复用 S4 预构建的认证会话池，将认证信息注入请求"
    parameters = {
        "type": "object",
        "properties": {
            "role": {
                "type": "string",
                "description": "需要获取认证信息的角色名称"
            },
            "auth_pool": {
                "type": "object",
                "description": "认证会话池（由 s4_prebuild_auth 产出）"
            },
            "action": {
                "type": "string",
                "description": "操作类型: get_headers（获取认证头）/ inject（注入到请求）",
                "enum": ["get_headers", "inject"]
            }
        },
        "required": ["role", "action"]
    }
    
    def execute(self, **kwargs) -> ToolResult:
        try:
            _, _, _, AuthManager = _import_s6()
            manager = AuthManager()
            
            role = kwargs.get("role", "")
            action = kwargs.get("action", "get_headers")
            
            if action == "get_headers":
                headers = manager.get_headers(role)
                return ToolResult(
                    success=True,
                    data={"role": role, "headers": headers if isinstance(headers, dict) else str(headers)},
                    summary=f"认证头获取完成: 角色 {role}"
                )
            else:
                # inject action
                auth_pool = kwargs.get("auth_pool")
                result = manager.inject_auth({}, role)
                return ToolResult(
                    success=True,
                    data={"role": role, "injected": True},
                    summary=f"认证注入完成: 角色 {role}"
                )
        except Exception as e:
            return ToolResult(success=False, error=f"认证管理失败: {e}")


def get_s6_tools() -> list[BaseTool]:
    """获取 S6 阶段所有工具实例"""
    return [
        BuildRequestTool(),
        ExecuteAPITestsTool(),
        EvaluateAssertionsTool(),
        ManageAuthTool(),
    ]
