"""
S4.5 - 健康检查器
==================
阻塞条件检测：目标不可达 / 工具不可用 / 主角色认证失败 → block/pass
"""

from dataclasses import dataclass, field
from enum import Enum
from typing import Optional


class HealthStatus(Enum):
    PASS = "pass"           # 全部通过，可继续
    BLOCK = "block"         # 存在阻塞条件
    WARN = "warn"           # 有警告但不阻塞


@dataclass
class HealthCheckItem:
    """单项健康检查结果"""
    name: str
    status: HealthStatus = HealthStatus.PASS
    is_blocking: bool = False     # 是否阻塞条件
    message: str = ""
    details: dict = field(default_factory=dict)


@dataclass
class HealthCheckResult:
    """健康检查总结果"""
    overall_status: HealthStatus = HealthStatus.PASS
    checks: list = field(default_factory=list)  # HealthCheckItem列表
    blocking_count: int = 0
    warning_count: int = 0
    pass_count: int = 0
    can_proceed: bool = True      # 是否可以继续

    def add_check(self, item: HealthCheckItem):
        """添加检查项"""
        self.checks.append(item)
        if item.status == HealthStatus.BLOCK and item.is_blocking:
            self.blocking_count += 1
            self.can_proceed = False
        elif item.status == HealthStatus.WARN:
            self.warning_count += 1
        else:
            self.pass_count += 1

        # 更新总体状态
        if self.blocking_count > 0:
            self.overall_status = HealthStatus.BLOCK
        elif self.warning_count > 0:
            self.overall_status = HealthStatus.WARN
        else:
            self.overall_status = HealthStatus.PASS


class HealthChecker:
    """
    S4.5 健康检查器
    综合评估环境是否就绪
    """

    def run_full_check(
        self,
        connectivity_report=None,
        auth_pool=None,
        tool_config=None,
    ) -> HealthCheckResult:
        """
        执行完整健康检查

        阻塞条件：
        1. 目标系统不可达
        2. 必要工具不可用（如JMeter未找到但性能测试已启用）
        3. 主角色认证失败

        警告条件：
        1. API文档不可达
        2. 非主角色认证失败
        3. SSH不可达

        Args:
            connectivity_report: S4.1连通性报告
            auth_pool: S4.2认证会话池
            tool_config: 工具配置

        Returns:
            HealthCheckResult 健康检查结果
        """
        result = HealthCheckResult()

        # 1. 目标系统可达性
        if connectivity_report:
            # 兼容两种格式：
            # - dict（来自 ToolResult.data）: {"target_reachable": True, ...}
            # - ConnectivityReport 对象: .target_system.status
            if isinstance(connectivity_report, dict):
                is_reachable = connectivity_report.get("target_reachable", True)
            else:
                target_status = connectivity_report.target_system.status
                if hasattr(target_status, 'value'):
                    is_reachable = target_status.value == "reachable"
                else:
                    is_reachable = str(target_status) == "reachable"

            result.add_check(HealthCheckItem(
                name="目标系统可达性",
                status=HealthStatus.PASS if is_reachable else HealthStatus.BLOCK,
                is_blocking=not is_reachable,
                message="目标系统可达" if is_reachable else "目标系统不可达",
            ))
        else:
            result.add_check(HealthCheckItem(
                name="目标系统可达性",
                status=HealthStatus.WARN,
                is_blocking=False,
                message="未执行连通性检测",
            ))

        # 2. 认证状态
        if auth_pool:
            # 兼容两种格式：
            # - dict（来自 ToolResult.data）: {"role_count": N, "method": "token"}
            # - AuthPool 对象: .sessions.items()
            if isinstance(auth_pool, dict):
                role_count = auth_pool.get("role_count", 0)
                result.add_check(HealthCheckItem(
                    name="认证状态",
                    status=HealthStatus.WARN if role_count > 0 else HealthStatus.BLOCK,
                    is_blocking=role_count == 0,
                    message=f"已预构建 {role_count} 个角色会话" if role_count > 0 else "无可用认证会话",
                ))
            else:
                for role, session in auth_pool.sessions.items():
                    is_primary = (role == auth_pool.primary_role)
                    auth_ok = hasattr(session, 'status') and str(session.status) in ["success", "Success"]

                    result.add_check(HealthCheckItem(
                        name=f"认证-{role}",
                        status=HealthStatus.PASS if auth_ok else (HealthStatus.BLOCK if is_primary else HealthStatus.WARN),
                        is_blocking=is_primary and not auth_ok,
                        message=f"{role}角色认证{'成功' if auth_ok else '失败'}",
                    ))

        # 3. 工具可用性
        if tool_config:
            self._check_tools(tool_config, result)

        return result

    def _check_tools(self, tool_config, result: HealthCheckResult):
        """检查工具可用性"""
        # TODO: 实际工具可用性检测
        # JMeter路径检测
        # ZAP路径检测
        # Playwright安装检测
        result.add_check(HealthCheckItem(
            name="测试工具可用性",
            status=HealthStatus.WARN,
            is_blocking=False,
            message="工具可用性检测待实现",
        ))
