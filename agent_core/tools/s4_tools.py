"""
S4 - 环境准备工具集
==================
将 S4 阶段的 3 个模块封装为 BaseTool 子类

工具列表：
- check_connectivity: 检测目标系统连通性
- prebuild_auth: 预构建认证会话
- check_health: 综合健康检查
"""

from typing import Any, Optional

from .base import BaseTool, ToolResult


def _import_s4():
    from skills.s4_environment import (
        ConnectivityChecker, AuthPrebuilder, HealthChecker,
    )
    return ConnectivityChecker, AuthPrebuilder, HealthChecker


class CheckConnectivityTool(BaseTool):
    """检测目标系统连通性"""
    
    name = "s4_check_connectivity"
    description = "检测目标系统、API 文档、SSH 的连通性，生成连通性报告"
    parameters = {
        "type": "object",
        "properties": {
            "base_url": {
                "type": "string",
                "description": "目标系统基础 URL"
            },
            "api_doc_url": {
                "type": "string",
                "description": "API 文档 URL"
            },
            "ssh_host": {
                "type": "string",
                "description": "SSH 主机地址"
            },
            "ssh_port": {
                "type": "integer",
                "description": "SSH 端口号，默认 22"
            },
            "timeout": {
                "type": "integer",
                "description": "超时时间（秒），默认 10"
            }
        },
        "required": ["base_url"]
    }
    
    def execute(self, **kwargs) -> ToolResult:
        try:
            ConnectivityChecker, *_ = _import_s4()
            checker = ConnectivityChecker()
            base_url = kwargs.get("base_url", "")
            
            report = checker.check_all(
                base_url=base_url,
                api_doc_url=kwargs.get("api_doc_url", ""),
                ssh_host=kwargs.get("ssh_host", ""),
                ssh_port=kwargs.get("ssh_port", 22),
                timeout=kwargs.get("timeout", 10),
            )
            
            target_ok = report.target_reachable if hasattr(report, 'target_reachable') else True
            api_doc_ok = report.api_doc_reachable if hasattr(report, 'api_doc_reachable') else True
            
            return ToolResult(
                success=True,
                data={"base_url": base_url,
                      "target_reachable": target_ok,
                      "api_doc_reachable": api_doc_ok},
                summary=f"连通性检测完成: 目标系统 {'✅' if target_ok else '❌'}, API文档 {'✅' if api_doc_ok else '❌'}"
            )
        except Exception as e:
            return ToolResult(success=False, error=f"连通性检测失败: {e}")


class PrebuildAuthTool(BaseTool):
    """预构建认证会话"""
    
    name = "s4_prebuild_auth"
    description = "预登录获取各角色 Token，构建认证会话池供后续模块复用。参数支持多种格式：roles 为角色列表，auth_config 为 JSON 字符串"
    parameters = {
        "type": "object",
        "properties": {
            "login_url": {
                "type": "string",
                "description": "登录接口 URL（可省略，由依赖注入自动填充 base_url）"
            },
            "roles": {
                "type": "array",
                "items": {"type": "object"},
                "description": "角色列表，每个角色包含 username/password/role_name"
            },
            "auth_type": {
                "type": "string",
                "description": "认证方式: token 或 basic（默认 token）"
            },
            "auth_config": {
                "type": "string",
                "description": "认证配置 JSON 字符串（如 '{\"username\":\"admin\",\"password\":\"123\"}'），与 roles 二选一"
            },
            "method": {
                "type": "string",
                "description": "认证方式: token 或 cookie",
                "enum": ["token", "cookie"]
            },
            "token_path": {
                "type": "string",
                "description": "Token 在响应 JSON 中的路径"
            }
        },
        "required": []
    }
    
    def execute(self, **kwargs) -> ToolResult:
        try:
            _, AuthPrebuilder, _ = _import_s4()
            builder = AuthPrebuilder()
            
            roles = kwargs.get("roles", [])
            login_url = kwargs.get("login_url", "")
            auth_config = kwargs.get("auth_config", "")
            method = kwargs.get("method") or kwargs.get("auth_type", "token")
            
            # 兼容多种 LLM 传入格式：
            # 1. roles 为 JSON 字符串 → 解析
            if isinstance(roles, str):
                try:
                    import json
                    roles = json.loads(roles)
                except (json.JSONDecodeError, TypeError):
                    roles = []
            
            # 2. 无 roles 但有 auth_config JSON 字符串 → 自动构造 roles
            if not roles and auth_config:
                try:
                    import json
                    config = json.loads(auth_config) if isinstance(auth_config, str) else auth_config
                    roles = [{
                        "username": config.get("username", ""),
                        "password": config.get("password", ""),
                        "role_name": config.get("role_name", config.get("username", "default")),
                    }]
                    if not login_url and config.get("login_url"):
                        login_url = config["login_url"]
                except (json.JSONDecodeError, TypeError):
                    pass
            
            # 3. 确保每个 role 元素是 dict
            if isinstance(roles, list):
                roles = [r if isinstance(r, dict) else {"username": str(r)} for r in roles]
            
            if not roles:
                return ToolResult(success=False, error="必须提供 roles 数组或 auth_config JSON 字符串")
            
            pool = builder.build_sessions(
                login_url=login_url,
                roles=roles,
                method=method,
                token_path=kwargs.get("token_path", ""),
            )
            
            role_count = len(pool.sessions) if hasattr(pool, 'sessions') else 0
            
            return ToolResult(
                success=True,
                data={"role_count": role_count, "method": kwargs.get("method", "token")},
                summary=f"认证预构建完成: {role_count} 个角色会话"
            )
        except Exception as e:
            return ToolResult(success=False, error=f"认证预构建失败: {e}")


class CheckHealthTool(BaseTool):
    """综合健康检查"""
    
    name = "s4_check_health"
    description = "综合评估环境是否就绪，包括目标系统可达性、认证状态和工具可用性"
    parameters = {
        "type": "object",
        "properties": {
            "connectivity_report": {
                "type": "object",
                "description": "连通性报告（由 s4_check_connectivity 产出）"
            },
            "auth_pool": {
                "type": "object",
                "description": "认证会话池（由 s4_prebuild_auth 产出）"
            },
            "tool_config": {
                "type": "object",
                "description": "工具配置信息"
            }
        },
        "required": []
    }
    
    def execute(self, **kwargs) -> ToolResult:
        try:
            _, _, HealthChecker = _import_s4()
            checker = HealthChecker()
            
            result = checker.run_full_check(
                connectivity_report=kwargs.get("connectivity_report"),
                auth_pool=kwargs.get("auth_pool"),
                tool_config=kwargs.get("tool_config"),
            )
            
            is_ready = result.is_ready if hasattr(result, 'is_ready') else True
            issues = result.issues if hasattr(result, 'issues') else []
            
            return ToolResult(
                success=True,
                data={"is_ready": is_ready, "issues_count": len(issues)},
                summary=f"健康检查完成: {'环境就绪 ✅' if is_ready else '环境未就绪 ❌'}"
            )
        except Exception as e:
            return ToolResult(success=False, error=f"健康检查失败: {e}")


def get_s4_tools() -> list[BaseTool]:
    """获取 S4 阶段所有工具实例"""
    return [
        CheckConnectivityTool(),
        PrebuildAuthTool(),
        CheckHealthTool(),
    ]
