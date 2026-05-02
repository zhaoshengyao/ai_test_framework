"""
S3.4 - 安全用例生成器
======================
从focus_areas映射到SecurityCheck + ZAP基础扫描配置
"""

from dataclasses import dataclass, field
from enum import Enum


class SecurityCheckType(Enum):
    """安全检测类型"""
    IDOR = "idor"                       # 越权访问
    PRICE_MANIPULATION = "price_manip"   # 价格篡改
    ID_ENUMERATION = "id_enum"          # ID枚举
    CAPTCHA_BYPASS = "captcha_bypass"   # 验证码绕过
    RATE_LIMIT_MISSING = "rate_limit"   # 限流缺失
    SENSITIVE_DATA = "sensitive_data"   # 敏感数据泄露
    SQL_INJECTION = "sqli"             # SQL注入
    XSS = "xss"                        # 跨站脚本
    CSRF = "csrf"                      # 跨站请求伪造
    AUTH_BYPASS = "auth_bypass"        # 认证绕过


@dataclass
class SecurityCheck:
    """安全检测项"""
    check_id: str
    check_type: SecurityCheckType
    name: str
    target_endpoint: str = ""
    method: str = "GET"
    severity: str = "medium"        # critical / high / medium / low
    params: dict = field(default_factory=dict)
    expected_behavior: str = ""     # 预期安全行为
    zap_scan_config: dict = field(default_factory=dict)  # ZAP扫描配置


# focus_areas → SecurityCheckType 映射
FOCUS_AREA_MAP = {
    "access_control": [SecurityCheckType.IDOR, SecurityCheckType.AUTH_BYPASS],
    "data_protection": [SecurityCheckType.SENSITIVE_DATA, SecurityCheckType.ID_ENUMERATION],
    "business_logic": [SecurityCheckType.PRICE_MANIPULATION, SecurityCheckType.CAPTCHA_BYPASS],
    "injection": [SecurityCheckType.SQL_INJECTION, SecurityCheckType.XSS],
    "api_security": [SecurityCheckType.RATE_LIMIT_MISSING, SecurityCheckType.CSRF],
}


class SecurityCaseGenerator:
    """
    S3.4 安全用例生成器
    从focus_areas生成安全检测项和ZAP扫描配置
    """

    def __init__(self):
        self.checks: list[SecurityCheck] = []
        self._check_counter = 0

    def generate_from_focus_areas(
        self,
        focus_areas: list[str],
        endpoints: list[dict],
    ) -> list[SecurityCheck]:
        """
        从关注区域生成安全检测项

        Args:
            focus_areas: 关注区域列表 (e.g. ["access_control", "injection"])
            endpoints: API端点列表

        Returns:
            SecurityCheck列表
        """
        check_types = set()
        for area in focus_areas:
            types = FOCUS_AREA_MAP.get(area, [])
            check_types.update(types)

        # 为每个端点 × 检测类型生成检测项
        for endpoint in endpoints:
            for ctype in check_types:
                check = self._create_check(endpoint, ctype)
                self.checks.append(check)

        return self.checks

    def generate_zap_base_scan(self, target_url: str) -> dict:
        """
        生成ZAP基础扫描配置

        Args:
            target_url: 目标URL

        Returns:
            ZAP扫描配置字典
        """
        return {
            "target_url": target_url,
            "scan_type": "base",         # base / active / spider
            "policy": "standard",
            "rules_to_ignore": [],
            "context_name": "auto_test_context",
            "authentication": {
                "method": "token",
                "login_url": "",
                "token_header": "Authorization",
            },
        }

    def _create_check(self, endpoint: dict, check_type: SecurityCheckType) -> SecurityCheck:
        """创建安全检测项"""
        self._check_counter += 1
        path = endpoint.get("path", "")
        method = endpoint.get("method", "GET").upper()

        severity_map = {
            SecurityCheckType.IDOR: "high",
            SecurityCheckType.PRICE_MANIPULATION: "critical",
            SecurityCheckType.SQL_INJECTION: "critical",
            SecurityCheckType.XSS: "high",
            SecurityCheckType.AUTH_BYPASS: "critical",
            SecurityCheckType.SENSITIVE_DATA: "high",
        }

        return SecurityCheck(
            check_id=f"SEC-{self._check_counter:04d}",
            check_type=check_type,
            name=f"{check_type.value} - {method} {path}",
            target_endpoint=path,
            method=method,
            severity=severity_map.get(check_type, "medium"),
        )
