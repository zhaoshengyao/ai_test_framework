"""
S4.1 - 连通检测器
==================
目标系统HTTP可达 + API文档可达+格式校验 + SSH
"""

from dataclasses import dataclass, field
from enum import Enum
from typing import Optional


class ConnectivityStatus(Enum):
    REACHABLE = "reachable"
    UNREACHABLE = "unreachable"
    PARTIAL = "partial"       # 部分可达
    NOT_CHECKED = "not_checked"


@dataclass
class ConnectivityResult:
    """单项连通检测结果"""
    target: str
    status: ConnectivityStatus = ConnectivityStatus.NOT_CHECKED
    latency_ms: float = -1
    status_code: int = -1
    error_message: str = ""
    details: dict = field(default_factory=dict)


@dataclass
class ConnectivityReport:
    """完整连通性报告"""
    target_system: ConnectivityResult = field(default_factory=lambda: ConnectivityResult(target="base_url"))
    api_doc: ConnectivityResult = field(default_factory=lambda: ConnectivityResult(target="api_doc_url"))
    ssh: ConnectivityResult = field(default_factory=lambda: ConnectivityResult(target="ssh"))
    overall_status: ConnectivityStatus = ConnectivityStatus.NOT_CHECKED
    blocking_issues: list = field(default_factory=list)

    def is_pass(self) -> bool:
        """是否通过（目标系统可达即可）"""
        return self.target_system.status == ConnectivityStatus.REACHABLE


class ConnectivityChecker:
    """
    S4.1 连通检测器
    检测目标系统、API文档、SSH的连通性
    """

    def check_all(
        self,
        base_url: str,
        api_doc_url: str = "",
        ssh_host: str = "",
        ssh_port: int = 22,
        timeout: int = 10,
    ) -> ConnectivityReport:
        """
        执行全部连通性检测

        Args:
            base_url: 目标系统URL
            api_doc_url: API文档URL
            ssh_host: SSH主机
            ssh_port: SSH端口
            timeout: 超时时间(秒)

        Returns:
            ConnectivityReport 连通性报告
        """
        report = ConnectivityReport()

        # 1. 目标系统HTTP可达
        report.target_system = self._check_http(base_url, timeout)

        # 2. API文档可达
        if api_doc_url:
            report.api_doc = self._check_http(api_doc_url, timeout)
            # 格式校验（检查返回的是否为JSON/YAML）
            if report.api_doc.status == ConnectivityStatus.REACHABLE:
                report.api_doc = self._validate_api_doc_format(api_doc_url, report.api_doc)

        # 3. SSH连通
        if ssh_host:
            report.ssh = self._check_ssh(ssh_host, ssh_port, timeout)

        # 综合状态判断
        report.overall_status = self._determine_overall(report)
        report.blocking_issues = self._find_blocking(report)

        return report

    def _check_http(self, url: str, timeout: int) -> ConnectivityResult:
        """HTTP连通性检测"""
        # TODO: 实际HTTP请求检测
        return ConnectivityResult(
            target=url,
            status=ConnectivityStatus.NOT_CHECKED,
            error_message="HTTP检测尚未实现，需安装httpx或requests",
        )

    def _validate_api_doc_format(self, url: str, result: ConnectivityResult) -> ConnectivityResult:
        """校验API文档格式"""
        # TODO: 实际格式校验
        result.details["format_valid"] = None
        result.details["format_note"] = "格式校验待实现"
        return result

    def _check_ssh(self, host: str, port: int, timeout: int) -> ConnectivityResult:
        """SSH连通性检测"""
        # TODO: 实际SSH检测（paramiko/socket）
        return ConnectivityResult(
            target=f"{host}:{port}",
            status=ConnectivityStatus.NOT_CHECKED,
            error_message="SSH检测尚未实现，需安装paramiko",
        )

    def _determine_overall(self, report: ConnectivityReport) -> ConnectivityStatus:
        """判断综合连通状态"""
        if report.target_system.status == ConnectivityStatus.REACHABLE:
            others = [report.api_doc.status, report.ssh.status]
            if any(s == ConnectivityStatus.UNREACHABLE for s in others):
                return ConnectivityStatus.PARTIAL
            return ConnectivityStatus.REACHABLE
        return ConnectivityStatus.UNREACHABLE

    def _find_blocking(self, report: ConnectivityReport) -> list:
        """查找阻塞问题"""
        issues = []
        if report.target_system.status == ConnectivityStatus.UNREACHABLE:
            issues.append("目标系统不可达 - 阻塞")
        return issues
