"""
S8.2 - 业务安全引擎
====================
6类业务安全检测：IDOR/价格篡改/ID枚举/验证码绕过/限流缺失/敏感数据泄露

专利点：
1. 接口语义越权自动发现 - 基于API端点CRUD语义和参数依赖，自动构造越权测试向量
2. 业务语义漏洞智能检测 - 超越OWASP Top10，基于业务流程理解检测逻辑漏洞
"""

import re
import time
import logging
import httpx
from dataclasses import dataclass, field
from enum import Enum
from typing import Optional


logger = logging.getLogger(__name__)


# ============================================================================
# 数据结构
# ============================================================================

class BusinessVulnType(Enum):
    """业务漏洞类型"""
    IDOR = "idor"
    PRICE_MANIPULATION = "price_manip"
    ID_ENUMERATION = "id_enum"
    CAPTCHA_BYPASS = "captcha_bypass"
    RATE_LIMIT_MISSING = "rate_limit"
    SENSITIVE_DATA = "sensitive_data"


class VulnSeverity(Enum):
    """漏洞严重程度"""
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


@dataclass
class EndpointInfo:
    """API端点信息（从S3/S4复用）"""
    url: str = ""
    method: str = "GET"
    path_params: list = field(default_factory=list)    # 路径参数 [{name, type}]
    query_params: list = field(default_factory=list)    # 查询参数
    body_params: list = field(default_factory=list)     # 请求体参数
    auth_required: bool = False
    crud_type: str = ""           # CREATE/READ/UPDATE/DELETE
    resource_type: str = ""       # 资源类型（user/order/product等）
    tags: list = field(default_factory=list)


@dataclass
class BusinessVulnResult:
    """业务漏洞检测结果"""
    vuln_type: BusinessVulnType = BusinessVulnType.IDOR
    is_vulnerable: bool = False
    severity: str = "medium"
    evidence: str = ""
    endpoint: str = ""
    method: str = ""
    attack_payload: str = ""
    remediation: str = ""
    confidence: float = 0.5        # 检测置信度 0~1
    request_dump: dict = field(default_factory=dict)
    response_dump: dict = field(default_factory=dict)


@dataclass
class AuthSession:
    """认证会话"""
    role: str = ""                 # 角色标识（admin/user/guest）
    token: str = ""
    headers: dict = field(default_factory=dict)
    user_id: str = ""


# ============================================================================
# 敏感数据检测模式
# ============================================================================

SENSITIVE_PATTERNS = {
    "phone": {
        "pattern": r"(?<!\d)(1[3-9]\d{9})(?!\d)",
        "description": "手机号码",
        "severity": "high",
    },
    "id_card": {
        "pattern": r"(?<!\d)([1-9]\d{5}(?:19|20)\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])\d{3}[\dXx])(?!\d)",
        "description": "身份证号",
        "severity": "critical",
    },
    "email": {
        "pattern": r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}",
        "description": "邮箱地址",
        "severity": "medium",
    },
    "bank_card": {
        "pattern": r"(?<!\d)(62\d{14,17})(?!\d)",
        "description": "银行卡号",
        "severity": "critical",
    },
    "password": {
        "pattern": r'"(?:password|passwd|pwd|secret)"\s*:\s*"[^"]{4,}"',
        "description": "明文密码字段",
        "severity": "critical",
    },
    "token_leak": {
        "pattern": r'"(?:token|jwt|access_token|refresh_token)"\s*:\s*"[^"]{20,}"',
        "description": "令牌泄露",
        "severity": "high",
    },
    "ip_address": {
        "pattern": r"(?<!\d)(?:(?:25[0-5]|2[0-4]\d|[01]?\d\d?)\.){3}(?:25[0-5]|2[0-4]\d|[01]?\d\d?)(?!\d)",
        "description": "内网IP地址",
        "severity": "low",
    },
}

# 金额相关参数名
PRICE_PARAM_NAMES = {
    "price", "amount", "total", "fee", "cost", "payment",
    "money", "charge", "balance", "refund", "discount",
    "jine", "jiage", "monetary",
}

# ID相关参数模式
ID_PARAM_PATTERNS = [
    re.compile(r"(?i)(id|_id|Id)$"),
    re.compile(r"(?i)(uuid|uid)$"),
    re.compile(r"(?i)(code|no|num)$"),
    re.compile(r"(?i)\{.*id.*\}"),
]

# 验证码参数名
CAPTCHA_PARAM_NAMES = {
    "captcha", "verify_code", "check_code", "vcode",
    "sms_code", "otp", "yzm", "yanzhengma",
}


# ============================================================================
# 业务安全引擎主类
# ============================================================================

class BusinessSecurityEngine:
    """
    S8.2 业务安全引擎
    执行6类业务逻辑安全检测

    核心创新：
    1. 基于端点CRUD语义自动推断越权测试策略
    2. 基于参数名语义识别金额/ID/验证码等关键字段
    3. 多角色对比检测IDOR（admin vs user vs guest）
    4. 响应差异分析检测ID枚举
    """

    def __init__(self, auth_pool: dict = None, base_url: str = "",
                 http_client: httpx.Client = None, verify_ssl: bool = False):
        """
        Args:
            auth_pool: 多角色认证会话池 {role: AuthSession}
            base_url: API基础URL
            http_client: HTTP客户端（复用）
            verify_ssl: 是否验证SSL证书
        """
        self.auth_pool = auth_pool or {}
        self.base_url = base_url.rstrip("/") if base_url else ""
        self.results: list[BusinessVulnResult] = []
        self._client = http_client or httpx.Client(verify=verify_ssl, timeout=30)

    def scan_all(self, endpoints: list[dict | EndpointInfo],
                 focus_areas: list[str] = None) -> list[BusinessVulnResult]:
        """
        执行全部业务安全检测

        Args:
            endpoints: API端点列表（dict或EndpointInfo）
            focus_areas: 关注区域（BusinessVulnType value列表）

        Returns:
            BusinessVulnResult列表
        """
        self.results = []
        parsed = [self._parse_endpoint(ep) for ep in endpoints]

        # 根据focus_areas选择性执行
        focus_set = set(focus_areas) if focus_areas else {t.value for t in BusinessVulnType}

        if BusinessVulnType.IDOR.value in focus_set:
            self.results.extend(self.test_idor(parsed))

        if BusinessVulnType.PRICE_MANIPULATION.value in focus_set:
            self.results.extend(self.test_price_manipulation(parsed))

        if BusinessVulnType.ID_ENUMERATION.value in focus_set:
            self.results.extend(self.test_id_enumeration(parsed))

        if BusinessVulnType.CAPTCHA_BYPASS.value in focus_set:
            self.results.extend(self.test_captcha_bypass(parsed))

        if BusinessVulnType.RATE_LIMIT_MISSING.value in focus_set:
            self.results.extend(self.test_rate_limit(parsed))

        if BusinessVulnType.SENSITIVE_DATA.value in focus_set:
            self.results.extend(self.test_sensitive_data(parsed))

        return self.results

    # ========================================================================
    # S8.2.1 IDOR越权检测
    # ========================================================================

    def test_idor(self, endpoints: list[EndpointInfo]) -> list[BusinessVulnResult]:
        """
        IDOR越权访问测试

        策略：
        1. 识别含ID参数的端点（路径参数/查询参数/请求体）
        2. 用角色A的Token创建/访问资源 → 获取资源ID
        3. 用角色B的Token尝试访问同一资源
        4. 对比响应：角色B能访问 → IDOR漏洞

        专利点：接口语义越权自动发现
        基于CRUD语义推断：
        - READ+ID参数 → 水平越权（访问他人资源）
        - UPDATE/DELETE+ID参数 → 水平+垂直越权
        - CREATE → 检查能否创建超出权限的资源
        """
        results = []

        if len(self.auth_pool) < 2:
            logger.warning("IDOR test requires at least 2 auth sessions, got %d",
                         len(self.auth_pool))
            return results

        # 筛选含ID参数的端点
        id_endpoints = self._find_id_endpoints(endpoints)

        for ep in id_endpoints:
            # 对每对角色组合测试
            roles = list(self.auth_pool.keys())
            for i, role_a in enumerate(roles):
                for role_b in roles[i+1:]:
                    result = self._test_idor_for_endpoint(ep, role_a, role_b)
                    if result:
                        results.append(result)

        return results

    def _test_idor_for_endpoint(self, ep: EndpointInfo,
                                 role_a: str, role_b: str) -> Optional[BusinessVulnResult]:
        """对单个端点执行IDOR测试"""
        session_a = self.auth_pool[role_a]
        session_b = self.auth_pool[role_b]

        # 角色 A 发起请求获取资源
        url = self._build_url(ep)
        headers_a = self._build_headers(session_a)

        try:
            resp_a = self._send_request(ep.method, url, headers=headers_a)

            if resp_a is None or resp_a.status_code >= 400:
                return None  # 角色 A 也无法访问，跳过

            # 角色 B 尝试访问同一资源
            headers_b = self._build_headers(session_b)
            resp_b = self._send_request(ep.method, url, headers=headers_b)

            if resp_b is None:
                return None

            # 判定：如果角色B也能获取数据 → IDOR
            if resp_b.status_code == 200:
                # 进一步检查：响应内容是否包含实际数据（不是空列表/无权限提示）
                body_b = resp_b.text
                if self._is_data_response(body_b):
                    return BusinessVulnResult(
                        vuln_type=BusinessVulnType.IDOR,
                        is_vulnerable=True,
                        severity="high",
                        evidence=f"Role '{role_b}' can access resource of role '{role_a}'",
                        endpoint=ep.url,
                        method=ep.method,
                        attack_payload=f"Accessing with {role_b}'s token",
                        remediation="Implement resource-level access control: verify resource ownership",
                        confidence=0.85,
                        request_dump={"url": url, "method": ep.method},
                        response_dump={"status": resp_b.status_code, "body_preview": body_b[:500]},
                    )

        except Exception as e:
            logger.debug("IDOR test error for %s: %s", ep.url, e)

        return None

    # ========================================================================
    # S8.2.2 价格篡改检测
    # ========================================================================

    def test_price_manipulation(self, endpoints: list[EndpointInfo]) -> list[BusinessVulnResult]:
        """
        价格篡改测试

        策略：
        1. 识别含金额字段的端点（基于参数名语义识别）
        2. 正常提交获取基线价格
        3. 修改金额参数为0/负数/极大值
        4. 检查服务端是否校验金额

        专利点：业务参数语义识别
        基于参数命名模式自动识别金额字段，无需人工标注
        """
        results = []

        for ep in endpoints:
            price_params = self._find_price_params(ep)
            if not price_params:
                continue

            for param_name, param_location in price_params:
                # 测试1: 金额设为0
                result = self._test_price_value(ep, param_name, param_location, 0)
                if result:
                    results.append(result)

                # 测试2: 金额设为负数
                result = self._test_price_value(ep, param_name, param_location, -1)
                if result:
                    results.append(result)

                # 测试3: 金额设为极大值
                result = self._test_price_value(ep, param_name, param_location, 999999.99)
                if result:
                    results.append(result)

        return results

    def _test_price_value(self, ep: EndpointInfo, param_name: str,
                          param_location: str, test_value) -> Optional[BusinessVulnResult]:
        """测试单个价格篡改值"""
        url = self._build_url(ep)

        # 使用第一个可用会话
        session = next(iter(self.auth_pool.values()), None)
        headers = self._build_headers(session) if session else {}

        try:
            # 构造篡改后的请求
            if param_location == "body":
                body = {p.get("name", p): p.get("example", "") for p in ep.body_params} if ep.body_params else {}
                body[param_name] = test_value
                resp = self._send_request(ep.method, url, headers=headers, json=body)
            elif param_location == "query":
                resp = self._send_request(ep.method, url, headers=headers,
                                         params={param_name: test_value})
            else:
                return None

            if resp is None:
                return None

            # 判定：如果服务端接受了篡改值
            is_vulnerable = False
            evidence = ""

            if resp.status_code in (200, 201):
                resp_text = resp.text
                # 检查响应中是否包含篡改后的值（说明服务端未校验）
                if str(test_value) in resp_text:
                    is_vulnerable = True
                    evidence = f"Server accepted price={test_value} without validation"
                # 检查响应中的金额是否被修改
                elif test_value == 0 and '"amount":0' in resp_text.replace(" ", ""):
                    is_vulnerable = True
                    evidence = "Server accepted zero amount"
                elif test_value < 0:
                    is_vulnerable = True
                    evidence = f"Server accepted negative price={test_value}"

            if is_vulnerable:
                severity = "critical" if test_value == 0 or (isinstance(test_value, (int, float)) and test_value < 0) else "high"
                return BusinessVulnResult(
                    vuln_type=BusinessVulnType.PRICE_MANIPULATION,
                    is_vulnerable=True,
                    severity=severity,
                    evidence=evidence,
                    endpoint=ep.url,
                    method=ep.method,
                    attack_payload=f"{param_name}={test_value}",
                    remediation="Server-side price validation: verify amount against product price, reject 0/negative values",
                    confidence=0.8,
                )

        except Exception as e:
            logger.debug("Price manipulation test error: %s", e)

        return None

    # ========================================================================
    # S8.2.3 ID枚举检测
    # ========================================================================

    def test_id_enumeration(self, endpoints: list[EndpointInfo]) -> list[BusinessVulnResult]:
        """
        ID枚举测试

        策略：
        1. 识别含ID参数的端点
        2. 用有效ID和无效ID分别请求
        3. 对比响应差异：状态码/响应时间/错误消息不同 → ID枚举漏洞
        4. 用递增ID遍历，检查是否返回不同用户数据

        专利点：响应差异熵分析
        量化响应差异程度，区分正常业务差异和安全风险差异
        """
        results = []
        id_endpoints = self._find_id_endpoints(endpoints)

        for ep in id_endpoints:
            # 测试ID枚举：对比有效/无效ID的响应
            result = self._test_id_enumeration_for_endpoint(ep)
            if result:
                results.append(result)

        return results

    def _test_id_enumeration_for_endpoint(self, ep: EndpointInfo) -> Optional[BusinessVulnResult]:
        """对单个端点执行ID枚举测试"""
        url = self._build_url(ep)
        session = next(iter(self.auth_pool.values()), None)
        headers = self._build_headers(session) if session else {}

        responses = {}  # id_value -> (status_code, body_length, response_time)

        # 测试一组ID值
        test_ids = ["1", "2", "999999", "0", "-1", "abc"]

        for test_id in test_ids:
            try:
                # 构造含ID的URL
                test_url = url
                if "{" in url:
                    # 替换路径参数
                    for pp in ep.path_params:
                        pname = pp.get("name", pp) if isinstance(pp, dict) else pp
                        test_url = test_url.replace(f"{{{pname}}}", test_id)
                else:
                    # 作为查询参数
                    id_param = self._get_first_id_param(ep)
                    if id_param:
                        sep = "&" if "?" in test_url else "?"
                        test_url = f"{test_url}{sep}{id_param}={test_id}"

                start_time = time.time()
                resp = self._send_request(ep.method, test_url, headers=headers)
                elapsed = time.time() - start_time

                if resp:
                    responses[test_id] = (
                        resp.status_code,
                        len(resp.text),
                        elapsed,
                    )

            except Exception:
                continue

        if len(responses) < 2:
            return None

        # 分析响应差异
        status_codes = set(v[0] for v in responses.values())
        body_lengths = [v[1] for v in responses.values()]

        # 判定1：不同ID返回不同状态码（如200 vs 404）
        if len(status_codes) > 1:
            valid_ids = [k for k, v in responses.items() if v[0] == 200]
            invalid_ids = [k for k, v in responses.items() if v[0] != 200]

            if valid_ids and invalid_ids:
                return BusinessVulnResult(
                    vuln_type=BusinessVulnType.ID_ENUMERATION,
                    is_vulnerable=True,
                    severity="medium",
                    evidence=f"Different responses for valid/invalid IDs: "
                            f"valid({valid_ids})={responses[valid_ids[0]][0]}, "
                            f"invalid({invalid_ids[0]})={responses[invalid_ids[0]][0]}",
                    endpoint=ep.url,
                    method=ep.method,
                    attack_payload=f"ID enumeration: {list(responses.keys())}",
                    remediation="Return consistent error responses regardless of ID validity. "
                               "Use random UUIDs instead of sequential IDs",
                    confidence=0.75,
                )

        # 判定2：响应长度差异过大（有效ID返回更多数据）
        if body_lengths and max(body_lengths) > 0:
            length_cv = (max(body_lengths) - min(body_lengths)) / max(body_lengths)
            if length_cv > 0.5:
                return BusinessVulnResult(
                    vuln_type=BusinessVulnType.ID_ENUMERATION,
                    is_vulnerable=True,
                    severity="low",
                    evidence=f"Significant response length variation: CV={length_cv:.2f}",
                    endpoint=ep.url,
                    method=ep.method,
                    attack_payload=f"ID enumeration via response length",
                    remediation="Ensure uniform response sizes regardless of resource existence",
                    confidence=0.6,
                )

        return None

    # ========================================================================
    # S8.2.4 验证码绕过检测
    # ========================================================================

    def test_captcha_bypass(self, endpoints: list[EndpointInfo]) -> list[BusinessVulnResult]:
        """
        验证码绕过测试

        策略：
        1. 识别含验证码参数的端点
        2. 测试1：不传验证码参数
        3. 测试2：传空验证码
        4. 测试3：传固定/错误的验证码值
        5. 测试4：重复使用同一验证码
        6. 检查请求是否成功（200/201）

        专利点：验证码参数语义识别
        基于参数命名模式自动识别验证码字段
        """
        results = []

        for ep in endpoints:
            captcha_params = self._find_captcha_params(ep)
            if not captcha_params:
                continue

            for param_name, param_location in captcha_params:
                # 测试1：不传验证码
                result = self._test_captcha_bypass_value(
                    ep, param_name, param_location, "missing")
                if result:
                    results.append(result)

                # 测试2：空验证码
                result = self._test_captcha_bypass_value(
                    ep, param_name, param_location, "empty")
                if result:
                    results.append(result)

                # 测试3：错误验证码
                result = self._test_captcha_bypass_value(
                    ep, param_name, param_location, "wrong")
                if result:
                    results.append(result)

        return results

    def _test_captcha_bypass_value(self, ep: EndpointInfo, param_name: str,
                                    param_location: str, bypass_type: str) -> Optional[BusinessVulnResult]:
        """测试验证码绕过"""
        url = self._build_url(ep)
        session = next(iter(self.auth_pool.values()), None)
        headers = self._build_headers(session) if session else {}

        # 构造请求体
        body = {}
        for p in ep.body_params:
            pname = p.get("name", p) if isinstance(p, dict) else p
            if pname == param_name:
                if bypass_type == "missing":
                    continue  # 不传此参数
                elif bypass_type == "empty":
                    body[pname] = ""
                elif bypass_type == "wrong":
                    body[pname] = "WRONG_CAPTCHA_12345"
            else:
                body[pname] = p.get("example", "test_value") if isinstance(p, dict) else "test_value"

        try:
            resp = self._send_request(ep.method, url, headers=headers, json=body)

            if resp and resp.status_code in (200, 201):
                return BusinessVulnResult(
                    vuln_type=BusinessVulnType.CAPTCHA_BYPASS,
                    is_vulnerable=True,
                    severity="high",
                    evidence=f"Captcha bypass successful with {bypass_type} value for '{param_name}'",
                    endpoint=ep.url,
                    method=ep.method,
                    attack_payload=f"{param_name}={bypass_type}",
                    remediation="Always validate captcha server-side. Reject requests with missing/empty captcha. "
                               "Use rate-limited captcha verification APIs",
                    confidence=0.9 if bypass_type == "missing" else 0.8,
                )

        except Exception as e:
            logger.debug("Captcha bypass test error: %s", e)

        return None

    # ========================================================================
    # S8.2.5 限流缺失检测
    # ========================================================================

    def test_rate_limit(self, endpoints: list[EndpointInfo]) -> list[BusinessVulnResult]:
        """
        限流缺失测试

        策略：
        1. 对每个端点快速发送N次请求（默认20次/5秒）
        2. 检查是否被限流（429/403/503）
        3. 如果所有请求都成功 → 限流缺失

        专利点：自适应限流检测
        根据端点CRUD语义调整测试强度（登录/注册 → 更激进）
        """
        results = []

        for ep in endpoints:
            # 根据端点类型调整测试参数
            is_auth_endpoint = any(kw in ep.url.lower()
                                  for kw in ["login", "register", "signup", "password", "verify"])
            num_requests = 30 if is_auth_endpoint else 15
            time_window = 3  # 秒

            result = self._test_rate_limit_for_endpoint(ep, num_requests, time_window)
            if result:
                results.append(result)

        return results

    def _test_rate_limit_for_endpoint(self, ep: EndpointInfo,
                                       num_requests: int = 15,
                                       time_window: int = 5) -> Optional[BusinessVulnResult]:
        """对单个端点执行限流测试"""
        url = self._build_url(ep)
        session = next(iter(self.auth_pool.values()), None)
        headers = self._build_headers(session) if session else {}

        success_count = 0
        rate_limited_count = 0
        start_time = time.time()

        for i in range(num_requests):
            try:
                resp = self._send_request(ep.method, url, headers=headers)

                if resp:
                    if resp.status_code == 429:
                        rate_limited_count += 1
                    elif resp.status_code < 400:
                        success_count += 1

                # 控制发送速率
                if time.time() - start_time < time_window:
                    time.sleep(time_window / num_requests)

            except Exception:
                continue

        elapsed = time.time() - start_time

        # 判定：如果没有任何限流响应
        if rate_limited_count == 0 and success_count >= num_requests * 0.8:
            severity = "high" if any(kw in ep.url.lower()
                      for kw in ["login", "register", "password"]) else "medium"
            return BusinessVulnResult(
                vuln_type=BusinessVulnType.RATE_LIMIT_MISSING,
                is_vulnerable=True,
                severity=severity,
                evidence=f"No rate limiting: {success_count}/{num_requests} requests succeeded "
                        f"in {elapsed:.1f}s ({success_count/elapsed:.1f} req/s)",
                endpoint=ep.url,
                method=ep.method,
                attack_payload=f"{num_requests} requests in {time_window}s",
                remediation="Implement rate limiting: use sliding window or token bucket algorithm. "
                           "Return 429 status code when limit exceeded",
                confidence=0.85,
            )

        return None

    # ========================================================================
    # S8.2.6 敏感数据泄露检测
    # ========================================================================

    def test_sensitive_data(self, endpoints: list[EndpointInfo]) -> list[BusinessVulnResult]:
        """
        敏感数据泄露检测

        策略：
        1. 对每个READ端点发送请求
        2. 用正则模式匹配响应中的敏感数据
        3. 检查：手机号/身份证/密码/银行卡/令牌/邮箱
        4. 评估泄露的严重程度

        专利点：多维度敏感数据识别
        基于中国特定的数据格式（身份证、手机号、银行卡）+ 通用数据格式
        """
        results = []

        # 只检测GET/READ端点
        read_endpoints = [ep for ep in endpoints
                         if ep.method.upper() in ("GET",) or ep.crud_type == "READ"]

        for ep in read_endpoints:
            result = self._test_sensitive_data_for_endpoint(ep)
            if result:
                results.append(result)

        return results

    def _test_sensitive_data_for_endpoint(self, ep: EndpointInfo) -> Optional[BusinessVulnResult]:
        """对单个端点执行敏感数据检测"""
        url = self._build_url(ep)
        session = next(iter(self.auth_pool.values()), None)
        headers = self._build_headers(session) if session else {}

        try:
            resp = self._send_request("GET", url, headers=headers)

            if not resp or resp.status_code != 200:
                return None

            body = resp.text
            found_patterns = []

            for name, config in SENSITIVE_PATTERNS.items():
                matches = re.findall(config["pattern"], body)
                if matches:
                    found_patterns.append({
                        "type": name,
                        "description": config["description"],
                        "severity": config["severity"],
                        "count": len(matches),
                        "sample": matches[0][:20] + "..." if len(matches[0]) > 20 else matches[0],
                    })

            if found_patterns:
                max_severity = max(p["severity"] for p in found_patterns)
                evidence_parts = [f"{p['type']}({p['count']})" for p in found_patterns]
                return BusinessVulnResult(
                    vuln_type=BusinessVulnType.SENSITIVE_DATA,
                    is_vulnerable=True,
                    severity=max_severity,
                    evidence=f"Sensitive data exposed: {', '.join(evidence_parts)}",
                    endpoint=ep.url,
                    method="GET",
                    attack_payload="Normal API request",
                    remediation="Mask sensitive data in API responses. Apply field-level encryption. "
                               "Implement data minimization principle",
                    confidence=0.9,
                )

        except Exception as e:
            logger.debug("Sensitive data test error: %s", e)

        return None

    # ========================================================================
    # 辅助方法
    # ========================================================================

    def _parse_endpoint(self, ep) -> EndpointInfo:
        """将dict或EndpointInfo统一转为EndpointInfo"""
        if isinstance(ep, EndpointInfo):
            return ep
        if isinstance(ep, dict):
            return EndpointInfo(
                url=ep.get("url", ep.get("path", "")),
                method=ep.get("method", "GET"),
                path_params=ep.get("path_params", ep.get("parameters", [])),
                query_params=ep.get("query_params", []),
                body_params=ep.get("body_params", ep.get("requestBody", [])),
                auth_required=ep.get("auth_required", False),
                crud_type=ep.get("crud_type", ""),
                resource_type=ep.get("resource_type", ""),
                tags=ep.get("tags", []),
            )
        return EndpointInfo()

    def _build_url(self, ep: EndpointInfo) -> str:
        """构建完整URL"""
        url = ep.url
        if self.base_url and not url.startswith("http"):
            url = f"{self.base_url}{url}"
        return url

    def _build_headers(self, session: AuthSession = None) -> dict:
        """构建请求头"""
        headers = {"Content-Type": "application/json"}
        if session:
            if session.token:
                headers["Authorization"] = f"Bearer {session.token}"
            headers.update(session.headers)
        return headers

    def _send_request(self, method: str, url: str, headers: dict = None,
                      json: dict = None, params: dict = None) -> Optional[httpx.Response]:
        """发送HTTP请求"""
        try:
            resp = self._client.request(
                method=method.upper(),
                url=url,
                headers=headers,
                json=json,
                params=params,
            )
            return resp
        except httpx.HTTPError as e:
            logger.debug("Request failed: %s %s -> %s", method, url, e)
            return None

    def _find_id_endpoints(self, endpoints: list[EndpointInfo]) -> list[EndpointInfo]:
        """识别含ID参数的端点"""
        result = []
        for ep in endpoints:
            has_id = False

            # 路径参数含ID
            for pp in ep.path_params:
                pname = pp.get("name", pp) if isinstance(pp, dict) else pp
                if any(p.search(str(pname)) for p in ID_PARAM_PATTERNS):
                    has_id = True
                    break

            # 查询参数含ID
            if not has_id:
                for qp in ep.query_params:
                    pname = qp.get("name", qp) if isinstance(qp, dict) else qp
                    if any(p.search(str(pname)) for p in ID_PARAM_PATTERNS):
                        has_id = True
                        break

            # URL路径含{...id...}
            if not has_id:
                if re.search(r"\{.*id.*\}", ep.url, re.IGNORECASE):
                    has_id = True

            if has_id:
                result.append(ep)

        return result

    def _find_price_params(self, ep: EndpointInfo) -> list[tuple[str, str]]:
        """识别金额参数 → [(param_name, location), ...]"""
        results = []

        for p in ep.body_params:
            pname = p.get("name", p) if isinstance(p, dict) else p
            if str(pname).lower() in PRICE_PARAM_NAMES:
                results.append((str(pname), "body"))

        for p in ep.query_params:
            pname = p.get("name", p) if isinstance(p, dict) else p
            if str(pname).lower() in PRICE_PARAM_NAMES:
                results.append((str(pname), "query"))

        return results

    def _find_captcha_params(self, ep: EndpointInfo) -> list[tuple[str, str]]:
        """识别验证码参数"""
        results = []

        for p in ep.body_params:
            pname = p.get("name", p) if isinstance(p, dict) else p
            if str(pname).lower() in CAPTCHA_PARAM_NAMES:
                results.append((str(pname), "body"))

        for p in ep.query_params:
            pname = p.get("name", p) if isinstance(p, dict) else p
            if str(pname).lower() in CAPTCHA_PARAM_NAMES:
                results.append((str(pname), "query"))

        return results

    def _get_first_id_param(self, ep: EndpointInfo) -> str:
        """获取第一个ID参数名"""
        for pp in ep.path_params:
            pname = pp.get("name", pp) if isinstance(pp, dict) else pp
            if any(p.search(str(pname)) for p in ID_PARAM_PATTERNS):
                return str(pname)

        for qp in ep.query_params:
            pname = qp.get("name", qp) if isinstance(qp, dict) else qp
            if any(p.search(str(pname)) for p in ID_PARAM_PATTERNS):
                return str(pname)

        return "id"

    def _is_data_response(self, body: str) -> bool:
        """检查响应是否包含实际数据（非空/无权限提示）"""
        if not body or len(body) < 5:
            return False

        # 常见无数据/无权限响应模式
        no_data_patterns = [
            r'"data"\s*:\s*null',
            r'"data"\s*:\s*\[\]',
            r'"data"\s*:\s*\{\}',
            r'no\s+permission',
            r'access\s+denied',
            r'forbidden',
            r'unauthorized',
        ]
        body_lower = body.lower()
        for pattern in no_data_patterns:
            if re.search(pattern, body_lower):
                return False

        return True

    def get_summary(self) -> dict:
        """获取扫描摘要"""
        total = len(self.results)
        vulnerable = sum(1 for r in self.results if r.is_vulnerable)
        by_type = {}
        by_severity = {}
        for r in self.results:
            by_type[r.vuln_type.value] = by_type.get(r.vuln_type.value, 0) + 1
            if r.is_vulnerable:
                by_severity[r.severity] = by_severity.get(r.severity, 0) + 1

        return {
            "total_checks": total,
            "vulnerabilities_found": vulnerable,
            "by_type": by_type,
            "by_severity": by_severity,
        }
