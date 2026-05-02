"""
S8.1 - ZAP控制器
=================
ZAP API模式驱动，完整安全扫描流程

ZAP API文档：https://www.zaproxy.org/docs/api/
核心流程：启动ZAP → 创建Context → 配置认证 → Spider爬虫 → 主动/被动扫描 → 告警获取

专利点：接口语义越权自动发现
基于API端点CRUD语义和参数依赖关系，自动构建越权测试向量
"""

import subprocess
import time
import logging
from pathlib import Path
import httpx
from dataclasses import dataclass, field
from typing import Optional
from enum import Enum


logger = logging.getLogger(__name__)


# ============================================================================
# 数据结构
# ============================================================================

class ScanType(Enum):
    BASE = "base"
    ACTIVE = "active"
    PASSIVE = "passive"
    SPIDER = "spider"
    AJAX_SPIDER = "ajax_spider"


class ScanStatus(Enum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    TIMEOUT = "timeout"


class AuthType(Enum):
    """认证类型"""
    FORM_BASED = "formBased"          # 表单认证
    HTTP_AUTH = "httpAuthentication"  # HTTP Basic/Digest
    SCRIPT_BASED = "scriptBased"      # 脚本认证
    JSON_BASED = "jsonBased"          # JSON API认证


class RiskLevel(Enum):
    """风险等级"""
    INFORMATIONAL = 0
    LOW = 1
    MEDIUM = 2
    HIGH = 3
    CRITICAL = 4  # ZAP无此等级，用于业务语义升级


@dataclass
class ZAPScanConfig:
    """ZAP扫描配置"""
    target_url: str = ""
    scan_type: ScanType = ScanType.BASE
    context_name: str = "auto_test_context"
    auth_type: AuthType = AuthType.JSON_BASED
    auth_config: dict = field(default_factory=dict)
    # auth_config 结构:
    #   login_url: str        登录接口URL
    #   username_field: str   用户名参数名
    #   password_field: str   密码参数名
    #   username: str         测试账号
    #   password: str         测试密码
    #   token_field: str      Token提取字段（JSON路径）
    #   verify_ssl: bool      是否验证SSL
    policy: str = "standard"  # standard / aggressive / moderate
    rules_to_ignore: list = field(default_factory=list)
    rules_to_enable: list = field(default_factory=list)
    max_scan_duration: int = 3600  # 最大扫描时间(秒)
    spider_max_depth: int = 5
    spider_max_duration: int = 30  # 分钟
    include_patterns: list = field(default_factory=list)  # URL包含模式
    exclude_patterns: list = field(default_factory=list)  # URL排除模式
    extra_headers: dict = field(default_factory=dict)      # 额外请求头


@dataclass
class ZAPAlert:
    """ZAP告警"""
    alert_id: str = ""
    plugin_id: str = ""
    name: str = ""
    risk: str = "medium"
    risk_code: int = 2
    confidence: str = "medium"
    confidence_code: int = 2
    url: str = ""
    method: str = ""
    param: str = ""
    attack: str = ""
    evidence: str = ""
    description: str = ""
    solution: str = ""
    reference: str = ""
    cwe_id: str = ""
    wasc_id: str = ""
    source: str = "zap"  # zap / business / custom


@dataclass
class ZAPScanResult:
    """ZAP扫描结果"""
    scan_type: ScanType = ScanType.BASE
    status: ScanStatus = ScanStatus.PENDING
    alerts: list = field(default_factory=list)
    total_alerts: int = 0
    by_risk: dict = field(default_factory=dict)
    scan_duration_seconds: float = 0
    spider_urls_found: int = 0
    error_message: str = ""
    scan_id: str = ""


@dataclass
class ZAPProgress:
    """扫描进度"""
    spider_progress: int = 0     # 0-100
    active_progress: int = 0     # 0-100
    passive_progress: int = 0    # 0-100
    alerts_found: int = 0
    urls_found: int = 0
    status_text: str = ""


# ============================================================================
# ZAP API 响应解析工具
# ============================================================================

class ZAPResponseParser:
    """ZAP API响应解析器"""

    @staticmethod
    def parse_alerts(json_data: list | dict) -> list[ZAPAlert]:
        """解析ZAP告警JSON为ZAPAlert列表"""
        alerts = []
        if isinstance(json_data, dict):
            # ZAP返回格式: {"site1": [alert1, alert2], "site2": [...]}
            for site, site_alerts in json_data.items():
                if isinstance(site_alerts, list):
                    for a in site_alerts:
                        alerts.append(ZAPResponseParser._dict_to_alert(a, site))
        elif isinstance(json_data, list):
            for a in json_data:
                alerts.append(ZAPResponseParser._dict_to_alert(a))
        return alerts

    @staticmethod
    def _dict_to_alert(a: dict, site: str = "") -> ZAPAlert:
        risk_map = {"informational": 0, "low": 1, "medium": 2, "high": 3}
        confidence_map = {"falsepositive": -1, "low": 1, "medium": 2, "high": 3, "confirmed": 3}
        return ZAPAlert(
            alert_id=str(a.get("id", a.get("alertId", ""))),
            plugin_id=str(a.get("pluginId", a.get("plugin_id", ""))),
            name=a.get("name", a.get("alert", "")),
            risk=str(a.get("risk", a.get("riskDesc", "medium")).split(" -")[0].strip().lower()),
            risk_code=int(a.get("riskCode", a.get("risk_code",
                        risk_map.get(str(a.get("risk", "")).lower(), 2)))),
            confidence=str(a.get("confidence", a.get("confidenceDesc", "medium"))
                          .split(" -")[0].strip().lower()),
            confidence_code=int(a.get("confidenceCode", a.get("confidence_code",
                              confidence_map.get(str(a.get("confidence", "")).lower(), 2)))),
            url=a.get("url", ""),
            method=a.get("method", ""),
            param=a.get("param", ""),
            attack=a.get("attack", ""),
            evidence=a.get("evidence", ""),
            description=a.get("description", ""),
            solution=a.get("solution", ""),
            reference=a.get("reference", ""),
            cwe_id=str(a.get("cweId", a.get("cwe_id", ""))),
            wasc_id=str(a.get("wascId", a.get("wasc_id", ""))),
            source=a.get("source", "zap"),
        )


# ============================================================================
# ZAP控制器主类
# ============================================================================

class ZAPController:
    """
    S8.1 ZAP控制器
    通过ZAP REST API驱动安全扫描

    ZAP API模式：
    1. 启动ZAP (若未运行)
    2. 创建Context
    3. 配置认证
    4. 执行Spider爬虫
    5. 执行主动/被动扫描
    6. 获取告警结果
    7. 停止ZAP
    """

    # ZAP API默认超时
    DEFAULT_TIMEOUT = 30.0
    # 扫描轮询间隔
    POLL_INTERVAL = 5

    def __init__(self, zap_path: str = "", zap_api_key: str = "",
                 zap_port: int = 8080, zap_host: str = "127.0.0.1"):
        """
        Args:
            zap_path: ZAP安装路径（包含zap.bat/zap.sh的目录）
            zap_api_key: ZAP API密钥
            zap_port: ZAP代理端口
            zap_host: ZAP主机地址
        """
        self.zap_path = zap_path
        self.api_key = zap_api_key
        self.zap_port = zap_port
        self.zap_host = zap_host
        self._zap_base_url = f"http://{zap_host}:{zap_port}"
        self._zap_process: Optional[subprocess.Popen] = None
        self._context_id: Optional[str] = None
        self._http_client: Optional[httpx.Client] = None

    # ========================================================================
    # 生命周期管理
    # ========================================================================

    def start_zap(self, timeout: int = 120) -> bool:
        """
        启动ZAP进程（API模式，无GUI）

        Args:
            timeout: 等待ZAP启动的最大秒数

        Returns:
            是否成功启动
        """
        # 先检查是否已运行
        if self.check_zap_running():
            logger.info("ZAP already running on port %s", self.zap_port)
            return True

        if not self.zap_path:
            logger.error("ZAP path not configured")
            return False

        # 路径安全校验：确保可执行文件存在且在合理范围内
        import platform
        is_windows = platform.system() == "Windows"
        zap_cmd = "zap.bat" if is_windows else "zap.sh"
        zap_exec = f"{self.zap_path}/{zap_cmd}"
        
        if not Path(zap_exec).is_file():
            logger.error("ZAP executable not found: %s", zap_exec)
            return False

        try:
            cmd = [
                zap_exec,
                "-daemon",              # 无头模式
                "-port", str(self.zap_port),
                "-host", self.zap_host,
                "-config", f"api.key={self.api_key}",
                "-config", "api.disablekey=false",
                "-config", "scanner.attackOnStart=false",
                "-config", "start.checkForUpdates=false",
            ]

            if is_windows:
                self._zap_process = subprocess.Popen(
                    cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                    creationflags=subprocess.CREATE_NO_WINDOW
                )
            else:
                self._zap_process = subprocess.Popen(
                    cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE
                )

            logger.info("ZAP starting on port %s (PID: %s)",
                       self.zap_port, self._zap_process.pid)

            # 等待ZAP API可用
            start_time = time.time()
            while time.time() - start_time < timeout:
                if self.check_zap_running():
                    logger.info("ZAP started successfully in %.1fs",
                               time.time() - start_time)
                    return True
                time.sleep(2)

            logger.error("ZAP failed to start within %ds", timeout)
            self.stop_zap()  # 超时后清理已启动的ZAP子进程，避免孤儿进程
            return False

        except FileNotFoundError:
            logger.error("ZAP executable not found: %s", zap_exec)
            return False
        except Exception as e:
            logger.error("Failed to start ZAP: %s", e)
            return False

    def stop_zap(self) -> bool:
        """停止ZAP进程"""
        try:
            if self._http_client:
                self._http_client.close()
                self._http_client = None

            # 优先通过API关闭
            if self.check_zap_running():
                self._api_get("/JSON/core/action/shutdown/")
                time.sleep(3)

            # 如果API关闭失败，杀进程
            if self._zap_process and self._zap_process.poll() is None:
                self._zap_process.terminate()
                try:
                    self._zap_process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    self._zap_process.kill()

            self._zap_process = None
            logger.info("ZAP stopped")
            return True

        except Exception as e:
            logger.error("Failed to stop ZAP: %s", e)
            return False

    def check_zap_running(self) -> bool:
        """检查ZAP是否运行"""
        try:
            resp = self._api_get("/JSON/core/view/version/")
            return resp is not None
        except Exception:
            return False

    # ========================================================================
    # Context 和 认证
    # ========================================================================

    def create_context(self, config: ZAPScanConfig) -> str:
        """
        创建ZAP Context

        Returns:
            context名称
        """
        # 创建Context
        resp = self._api_get("/JSON/context/action/newContext/",
                           params={"contextName": config.context_name})
        self._context_id = str(resp.get("contextId", "1")) if resp else "1"

        # 配置包含/排除模式
        for pattern in config.include_patterns:
            self._api_get("/JSON/context/action/includeInContext/",
                         params={"contextName": config.context_name,
                                "regex": pattern})

        for pattern in config.exclude_patterns:
            self._api_get("/JSON/context/action/excludeFromContext/",
                         params={"contextName": config.context_name,
                                "regex": pattern})

        logger.info("Created context: %s (id=%s)", config.context_name, self._context_id)
        return config.context_name

    def configure_auth(self, auth_config: dict, context_name: str = "") -> bool:
        """
        配置认证

        Args:
            auth_config: 认证配置（见ZAPScanConfig.auth_config说明）
            context_name: Context名称

        Returns:
            是否配置成功
        """
        ctx = context_name or "auto_test_context"
        auth_type = auth_config.get("auth_type", "jsonBased")
        login_url = auth_config.get("login_url", "")
        username = auth_config.get("username", "")
        password = auth_config.get("password", "")

        if not login_url:
            logger.warning("No login_url provided, skipping auth config")
            return False

        try:
            # 1. 设置认证方法
            if auth_type == "formBased":
                login_request_body = (
                    f"username={auth_config.get('username_field', 'username')}"
                    f"={{%username%}}&"
                    f"password={auth_config.get('password_field', 'password')}"
                    f"={{%password%}}"
                )
                self._api_get("/JSON/authentication/action/setAuthenticationMethod/",
                             params={
                                 "contextId": self._context_id or "1",
                                 "authMethodName": "formBasedAuthentication",
                                 "authMethodConfigParams":
                                     f"loginUrl={login_url}&loginRequestData={login_request_body}"
                             })
            elif auth_type == "jsonBased":
                # JSON API认证 - 自定义脚本
                login_body = auth_config.get("login_body", "{}")
                self._api_get("/JSON/authentication/action/setAuthenticationMethod/",
                             params={
                                 "contextId": self._context_id or "1",
                                 "authMethodName": "jsonBasedAuthentication",
                                 "authMethodConfigParams":
                                     f"loginUrl={login_url}&loginBody={login_body}"
                             })
            elif auth_type == "httpAuthentication":
                self._api_get("/JSON/authentication/action/setAuthenticationMethod/",
                             params={
                                 "contextId": self._context_id or "1",
                                 "authMethodName": "httpAuthentication",
                             })

            # 2. 设置用户凭据
            resp = self._api_get("/JSON/users/action/newUser/",
                               params={"contextId": self._context_id or "1",
                                      "name": f"test_user_{username}"})
            user_id = str(resp.get("userId", "0")) if resp else "0"

            # 3. 设置认证凭据
            cred_config = ""
            if auth_type == "formBased":
                cred_config = (
                    f"username={username}&password={password}"
                )
            elif auth_type == "jsonBased":
                cred_config = (
                    f"username={username}&password={password}"
                )

            if cred_config:
                self._api_get("/JSON/users/action/setAuthenticationCredentials/",
                             params={
                                 "contextId": self._context_id or "1",
                                 "userId": user_id,
                                 "authCredentialsConfigParams": cred_config
                             })

            # 4. 启用用户
            self._api_get("/JSON/users/action/setUserEnabled/",
                         params={"contextId": self._context_id or "1",
                                "userId": user_id, "enabled": "true"})

            # 5. 设置强制用户模式
            self._api_get("/JSON/forcedUser/action/setForcedUser/",
                         params={"contextId": self._context_id or "1",
                                "userId": user_id})
            self._api_get("/JSON/forcedUser/action/setForcedUserModeEnabled/",
                         params={"enabled": "true"})

            # 6. 如果有额外header（如Authorization），通过replacer添加
            if auth_config.get("token_field") or auth_config.get("extra_headers"):
                headers = auth_config.get("extra_headers", {})
                for header_name, header_value in headers.items():
                    self._api_get("/JSON/replacer/action/addReplacer/",
                                 params={
                                     "description": f"auto_{header_name}",
                                     "enabled": "true",
                                     "matchtype": "REQ_HEADER",
                                     "matchregex": "false",
                                     "matchstring": header_name,
                                     "replacement": header_value,
                                 })

            logger.info("Auth configured: type=%s, user=%s", auth_type, username)
            return True

        except Exception as e:
            logger.error("Failed to configure auth: %s", e)
            return False

    # ========================================================================
    # Spider 爬虫
    # ========================================================================

    def execute_spider(self, target_url: str, context_name: str = "",
                       max_depth: int = 5, max_duration: int = 30) -> dict:
        """
        执行Spider爬虫

        Args:
            target_url: 目标URL
            context_name: Context名称
            max_depth: 最大爬取深度
            max_duration: 最大爬取时间(分钟)

        Returns:
            {"status": str, "urls_found": int, "scan_id": str}
        """
        ctx = context_name or "auto_test_context"

        # 访问目标URL（让ZAP识别目标）
        self._api_get("/JSON/core/action/accessUrl/",
                     params={"url": target_url, "followRedirects": "true"})

        # 启动Spider
        params = {
            "url": target_url,
            "maxChildren": "",
            "recurse": "true",
            "contextName": ctx,
            "subtreeOnly": "false",
        }
        resp = self._api_get("/JSON/spider/action/scan/", params=params)
        scan_id = str(resp.get("scan", "0")) if resp else "0"

        # 轮询进度
        start_time = time.time()
        max_seconds = max_duration * 60
        while time.time() - start_time < max_seconds:
            status_resp = self._api_get("/JSON/spider/view/status/",
                                       params={"scanId": scan_id})
            progress = int(status_resp.get("status", "0")) if status_resp else 0

            if progress >= 100:
                break
            time.sleep(self.POLL_INTERVAL)

        # 获取发现的URL数量
        results_resp = self._api_get("/JSON/spider/view/results/",
                                    params={"scanId": scan_id})
        urls_found = len(results_resp) if isinstance(results_resp, list) else 0

        logger.info("Spider completed: %d URLs found (scan_id=%s)", urls_found, scan_id)
        return {
            "status": "completed",
            "urls_found": urls_found,
            "scan_id": scan_id,
        }

    def execute_ajax_spider(self, target_url: str, max_duration: int = 30) -> dict:
        """
        执行AJAX Spider爬虫（用于SPA应用）

        Returns:
            {"status": str, "urls_found": int}
        """
        # 访问目标
        self._api_get("/JSON/core/action/accessUrl/",
                     params={"url": target_url, "followRedirects": "true"})

        # 启动AJAX Spider
        self._api_get("/JSON/ajaxSpider/action/scan/",
                     params={"url": target_url})

        # 轮询
        start_time = time.time()
        max_seconds = max_duration * 60
        while time.time() - start_time < max_seconds:
            status_resp = self._api_get("/JSON/ajaxSpider/view/status/")
            if status_resp and status_resp.get("status") == "stopped":
                break
            time.sleep(self.POLL_INTERVAL)

        # 获取结果
        results_resp = self._api_get("/JSON/ajaxSpider/view/results/")
        urls_found = len(results_resp.get("results", [])) if isinstance(results_resp, dict) else 0

        return {"status": "completed", "urls_found": urls_found}

    # ========================================================================
    # 主动扫描
    # ========================================================================

    def execute_active_scan(self, target_url: str, context_name: str = "",
                            policy: str = "standard",
                            max_duration: int = 3600) -> ZAPScanResult:
        """
        执行主动扫描

        Args:
            target_url: 目标URL
            context_name: Context名称
            policy: 扫描策略
            max_duration: 最大扫描时间(秒)

        Returns:
            ZAPScanResult
        """
        result = ZAPScanResult(scan_type=ScanType.ACTIVE, status=ScanStatus.RUNNING)
        start_time = time.time()
        ctx = context_name or "auto_test_context"

        try:
            # 确保被动扫描完成
            self._wait_passive_scan()

            # 启动主动扫描
            params = {
                "url": target_url,
                "recurse": "true",
                "inScopeOnly": "true",
                "scanPolicyName": policy,
                "method": "",
                "postData": "",
                "contextId": self._context_id or "1",
            }
            resp = self._api_get("/JSON/ascan/action/scan/", params=params)
            scan_id = str(resp.get("scan", "0")) if resp else "0"
            result.scan_id = scan_id

            # 轮询进度
            while time.time() - start_time < max_duration:
                status_resp = self._api_get("/JSON/ascan/view/status/",
                                           params={"scanId": scan_id})
                progress = int(status_resp.get("status", "0")) if status_resp else 100

                if progress >= 100:
                    break

                # 更新进度
                result.status = ScanStatus.RUNNING
                time.sleep(self.POLL_INTERVAL)

            # 检查是否超时
            if time.time() - start_time >= max_duration:
                result.status = ScanStatus.TIMEOUT
                logger.warning("Active scan timed out after %ds", max_duration)
            else:
                result.status = ScanStatus.COMPLETED

        except Exception as e:
            result.status = ScanStatus.FAILED
            result.error_message = str(e)
            logger.error("Active scan failed: %s", e)

        result.scan_duration_seconds = time.time() - start_time
        return result

    def execute_passive_scan(self, target_url: str) -> ZAPScanResult:
        """
        执行被动扫描（Spider后自动进行，等待完成即可）

        Returns:
            ZAPScanResult
        """
        result = ZAPScanResult(scan_type=ScanType.PASSIVE, status=ScanStatus.RUNNING)
        start_time = time.time()

        try:
            records = self._wait_passive_scan()
            result.status = ScanStatus.COMPLETED
            result.spider_urls_found = records

        except Exception as e:
            result.status = ScanStatus.FAILED
            result.error_message = str(e)

        result.scan_duration_seconds = time.time() - start_time
        return result

    # ========================================================================
    # 告警获取
    # ========================================================================

    def get_alerts(self, base_url: str = "") -> list[ZAPAlert]:
        """
        获取扫描告警

        Args:
            base_url: 过滤指定URL的告警，空=获取全部

        Returns:
            ZAPAlert列表
        """
        params = {}
        if base_url:
            params["baseurl"] = base_url

        resp = self._api_get("/JSON/alert/view/alerts/",
                           params=params)

        if not resp:
            return []

        # ZAP返回格式: {"alerts": [...]} 或直接是列表
        raw_alerts = resp.get("alerts", resp) if isinstance(resp, dict) else resp
        return ZAPResponseParser.parse_alerts(raw_alerts)

    def get_alerts_summary(self, base_url: str = "") -> dict:
        """
        获取告警摘要统计

        Returns:
            {"total": int, "by_risk": {risk_level: count}, "by_plugin": {plugin_id: count}}
        """
        alerts = self.get_alerts(base_url)

        by_risk = {}
        by_plugin = {}
        for alert in alerts:
            risk = alert.risk
            by_risk[risk] = by_risk.get(risk, 0) + 1
            if alert.plugin_id:
                by_plugin[alert.plugin_id] = by_plugin.get(alert.plugin_id, 0) + 1

        return {
            "total": len(alerts),
            "by_risk": by_risk,
            "by_plugin": by_plugin,
        }

    def get_progress(self) -> ZAPProgress:
        """
        获取扫描进度

        Returns:
            ZAPProgress
        """
        progress = ZAPProgress()

        # Spider进度
        spider_resp = self._api_get("/JSON/spider/view/status/")
        if spider_resp:
            progress.spider_progress = int(spider_resp.get("status", "0"))

        # Active Scan进度
        ascan_resp = self._api_get("/JSON/ascan/view/status/")
        if ascan_resp:
            progress.active_progress = int(ascan_resp.get("status", "0"))

        # 被动扫描记录数
        pscan_resp = self._api_get("/JSON/pscan/view/recordsToScan/")
        if pscan_resp:
            progress.passive_progress = 100 - int(pscan_resp.get("recordsToScan", "0"))

        # 告警数
        progress.alerts_found = len(self.get_alerts())

        # URL数
        sites_resp = self._api_get("/JSON/core/view/sites/")
        if sites_resp and isinstance(sites_resp, list):
            progress.urls_found = len(sites_resp)

        return progress

    # ========================================================================
    # 完整扫描流程
    # ========================================================================

    def run_full_scan(self, config: ZAPScanConfig) -> ZAPScanResult:
        """
        执行完整安全扫描流程

        流程: Spider → Passive Scan → Active Scan → 告警收集

        Args:
            config: 扫描配置

        Returns:
            ZAPScanResult
        """
        result = ZAPScanResult(
            scan_type=ScanType.BASE,
            status=ScanStatus.RUNNING
        )
        start_time = time.time()

        try:
            # Step 1: 创建Context
            self.create_context(config)

            # Step 2: 配置认证
            if config.auth_config:
                self.configure_auth(config.auth_config, config.context_name)

            # Step 3: Spider爬虫
            logger.info("Step 1: Spider scanning %s", config.target_url)
            spider_result = self.execute_spider(
                config.target_url,
                config.context_name,
                config.spider_max_depth,
                config.spider_max_duration,
            )
            result.spider_urls_found = spider_result.get("urls_found", 0)

            # Step 4: 等待被动扫描
            logger.info("Step 2: Waiting for passive scan")
            self._wait_passive_scan()

            # Step 5: 主动扫描
            logger.info("Step 3: Active scanning %s", config.target_url)
            active_result = self.execute_active_scan(
                config.target_url,
                config.context_name,
                config.policy,
                config.max_scan_duration,
            )
            result.scan_id = active_result.scan_id

            # Step 6: 收集告警
            logger.info("Step 4: Collecting alerts")
            result.alerts = self.get_alerts(config.target_url)
            result.total_alerts = len(result.alerts)

            # 按风险等级统计
            result.by_risk = {}
            for alert in result.alerts:
                result.by_risk[alert.risk] = result.by_risk.get(alert.risk, 0) + 1

            result.status = ScanStatus.COMPLETED

        except Exception as e:
            result.status = ScanStatus.FAILED
            result.error_message = str(e)
            logger.error("Full scan failed: %s", e)

        result.scan_duration_seconds = time.time() - start_time
        return result

    # ========================================================================
    # 离线分析（不需要运行ZAP）
    # ========================================================================

    @staticmethod
    def parse_zap_report(report_path: str) -> list[ZAPAlert]:
        """
        解析ZAP导出的JSON/XML报告（离线模式）

        Args:
            report_path: 报告文件路径

        Returns:
            ZAPAlert列表
        """
        import json
        import xml.etree.ElementTree as ET

        path = str(report_path)
        alerts = []

        if path.endswith(".json"):
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            # ZAP JSON报告格式
            raw_alerts = data.get("alerts", data) if isinstance(data, dict) else data
            alerts = ZAPResponseParser.parse_alerts(raw_alerts)

        elif path.endswith(".xml"):
            tree = ET.parse(path)
            root = tree.getroot()
            for alert_elem in root.iter("alertitem"):
                alert = ZAPAlert(
                    plugin_id=alert_elem.findtext("pluginid", ""),
                    name=alert_elem.findtext("alert", ""),
                    risk=alert_elem.findtext("riskdesc", "medium").split(" -")[0].strip().lower(),
                    confidence=alert_elem.findtext("confidence", "medium")
                              .split(" -")[0].strip().lower(),
                    url=alert_elem.findtext("uri", ""),
                    method=alert_elem.findtext("method", ""),
                    param=alert_elem.findtext("param", ""),
                    attack=alert_elem.findtext("attack", ""),
                    evidence=alert_elem.findtext("evidence", ""),
                    description=alert_elem.findtext("desc", ""),
                    solution=alert_elem.findtext("solution", ""),
                    reference=alert_elem.findtext("reference", ""),
                    cwe_id=alert_elem.findtext("cweid", ""),
                    wasc_id=alert_elem.findtext("wascid", ""),
                    source="zap_report",
                )
                alerts.append(alert)

        return alerts

    # ========================================================================
    # 内部工具方法
    # ========================================================================

    def _get_client(self) -> httpx.Client:
        """获取HTTP客户端（通过ZAP代理）"""
        if self._http_client is None or self._http_client.is_closed:
            self._http_client = httpx.Client(
                base_url=self._zap_base_url,
                timeout=self.DEFAULT_TIMEOUT,
                verify=False,
            )
        return self._http_client

    def _api_get(self, path: str, params: dict = None) -> Optional[dict]:
        """
        调用ZAP REST API (GET)

        Args:
            path: API路径（如 /JSON/core/view/version/）
            params: 查询参数

        Returns:
            JSON响应dict，失败返回None
        """
        try:
            client = self._get_client()
            # 所有API调用都需要apikey
            if params is None:
                params = {}
            if self.api_key:
                params["apikey"] = self.api_key

            resp = client.get(path, params=params)
            if resp.status_code == 200:
                return resp.json()
            else:
                logger.warning("ZAP API returned %d: %s", resp.status_code, resp.text[:200])
                return None
        except httpx.ConnectError:
            return None
        except Exception as e:
            logger.debug("ZAP API call failed: %s %s", path, e)
            return None

    def _api_post(self, path: str, data: dict = None) -> Optional[dict]:
        """调用ZAP REST API (POST)"""
        try:
            client = self._get_client()
            if data is None:
                data = {}
            if self.api_key:
                data["apikey"] = self.api_key

            resp = client.post(path, data=data)
            if resp.status_code == 200:
                return resp.json()
            return None
        except Exception as e:
            logger.debug("ZAP API POST failed: %s %s", path, e)
            return None

    def _wait_passive_scan(self, timeout: int = 300) -> int:
        """
        等待被动扫描完成

        Returns:
            剩余待扫描记录数
        """
        start_time = time.time()
        while time.time() - start_time < timeout:
            resp = self._api_get("/JSON/pscan/view/recordsToScan/")
            if resp:
                records = int(resp.get("recordsToScan", "0"))
                if records == 0:
                    return 0
            time.sleep(2)
        return -1  # timeout

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.stop_zap()
        return False
