"""
S8 - 安全测试
==============
模块：ZAP控制器 / 业务安全引擎 / 误报过滤器 / 攻击链构建器

S8.1 ZAPController    - ZAP API模式驱动，执行主动/被动扫描
S8.2 BusinessSecurityEngine - 6类业务安全检测（IDOR/价格篡改/ID枚举/验证码绕过/限流缺失/敏感数据泄露）
S8.3 FalsePositiveFilter - 三级误报过滤（L1规则+L2重放+L3置信度）
S8.4 AttackChainBuilder  - 攻击链智能构建（漏洞依赖图+可行性量化）
"""

from .zap_controller import (
    ZAPController,
    ZAPScanConfig,
    ZAPScanResult,
    ZAPAlert,
    ZAPProgress,
    ScanType,
    ScanStatus,
    AuthType,
    RiskLevel,
    ZAPResponseParser,
)

from .business_security_engine import (
    BusinessSecurityEngine,
    BusinessVulnType,
    BusinessVulnResult,
    EndpointInfo,
    AuthSession,
    VulnSeverity,
    SENSITIVE_PATTERNS,
    PRICE_PARAM_NAMES,
    CAPTCHA_PARAM_NAMES,
)

from .false_positive_filter import (
    FalsePositiveFilter,
    FilteredAlert,
    FilterLevel,
    AlertVerdict,
    FALSE_POSITIVE_RULES,
    TRUE_POSITIVE_RULES,
)

from .attack_chain_builder import (
    AttackChainBuilder,
    AttackChain,
    AttackStep,
    VulnNode,
    VulnCategory,
    AttackComplexity,
    CHAIN_TEMPLATES,
    SEVERITY_SCORES,
)

__all__ = [
    # S8.1 ZAP
    "ZAPController",
    "ZAPScanConfig",
    "ZAPScanResult",
    "ZAPAlert",
    "ZAPProgress",
    "ScanType",
    "ScanStatus",
    "AuthType",
    "RiskLevel",
    "ZAPResponseParser",
    # S8.2 Business Security
    "BusinessSecurityEngine",
    "BusinessVulnType",
    "BusinessVulnResult",
    "EndpointInfo",
    "AuthSession",
    "VulnSeverity",
    "SENSITIVE_PATTERNS",
    "PRICE_PARAM_NAMES",
    "CAPTCHA_PARAM_NAMES",
    # S8.3 False Positive Filter
    "FalsePositiveFilter",
    "FilteredAlert",
    "FilterLevel",
    "AlertVerdict",
    "FALSE_POSITIVE_RULES",
    "TRUE_POSITIVE_RULES",
    # S8.4 Attack Chain
    "AttackChainBuilder",
    "AttackChain",
    "AttackStep",
    "VulnNode",
    "VulnCategory",
    "AttackComplexity",
    "CHAIN_TEMPLATES",
    "SEVERITY_SCORES",
]
