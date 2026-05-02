"""
S8.3 - 误报过滤器
==================
三级过滤：L1规则过滤 → L2重放验证 → L3置信度评分

专利点：三级误报过滤机制
L1: 基于已知误报模式库的规则过滤（快速、确定性高）
L2: HTTP重放验证（重新发送攻击请求确认可复现性）
L3: 多维度置信度评分（综合判定不确定项）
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

class FilterLevel(Enum):
    RULE = "rule"
    REPLAY = "replay"
    CONFIDENCE = "confidence"


class AlertVerdict(Enum):
    TRUE_POSITIVE = "true_positive"
    FALSE_POSITIVE = "false_positive"
    NEEDS_REVIEW = "needs_review"
    LIKELY_FALSE = "likely_false"
    LIKELY_TRUE = "likely_true"


@dataclass
class FilteredAlert:
    """过滤后的告警"""
    original_alert: dict = field(default_factory=dict)
    verdict: AlertVerdict = AlertVerdict.NEEDS_REVIEW
    filter_level: FilterLevel = FilterLevel.RULE
    filter_reason: str = ""
    replay_result: dict = field(default_factory=dict)
    confidence: float = 0.5
    confidence_breakdown: dict = field(default_factory=dict)
    replay_status_code: int = 0
    replay_body_match: bool = False
    replay_attempts: int = 0


# ============================================================================
# L1: 误报规则库
# ============================================================================

FALSE_POSITIVE_RULES = [
    {
        "plugin_id": "10038",
        "reason": "Content-Type missing in REST API - common and non-security issue",
        "confidence": 0.95,
    },
    {
        "plugin_id": "10021",
        "reason": "X-Content-Type-Options header missing - not a business security risk",
        "confidence": 0.90,
    },
    {
        "plugin_id": "10020",
        "reason": "X-FRAME-OPTIONS header missing - irrelevant for API endpoints",
        "confidence": 0.85,
    },
    {
        "plugin_id": "10017",
        "reason": "Cache control not specified - information disclosure risk is low for APIs",
        "confidence": 0.80,
    },
    {
        "plugin_id": "10019",
        "reason": "Re-examine Cache-control directives - typically not exploitable",
        "confidence": 0.85,
    },
    {
        "plugin_id": "10039",
        "reason": "X-Content-Type-Options header missing - low risk for JSON APIs",
        "confidence": 0.90,
    },
    {
        "pattern": "sitemap.xml",
        "reason": "sitemap.xml is public information",
        "confidence": 0.95,
    },
    {
        "pattern": "robots.txt",
        "reason": "robots.txt is a public configuration file",
        "confidence": 0.95,
    },
    {
        "pattern": "favicon.ico",
        "reason": "favicon.ico is a standard browser request, not a security issue",
        "confidence": 0.95,
    },
    {
        "evidence_pattern": "Storable and Cacheable",
        "reason": "Cache-related metadata, not an exploitable vulnerability",
        "confidence": 0.85,
    },
    {
        "plugin_id": "90022",
        "reason": "Application Error disclosure - common in development/staging, low risk",
        "confidence": 0.70,
    },
]

TRUE_POSITIVE_RULES = [
    {
        "plugin_id": "40012",
        "min_confidence_code": 2,
        "reason": "XSS vulnerability - high priority true positive",
    },
    {
        "plugin_id": "40018",
        "min_confidence_code": 2,
        "reason": "SQL Injection - critical true positive",
    },
    {
        "plugin_id": "40019",
        "min_confidence_code": 2,
        "reason": "SQL Injection (MySQL) - critical true positive",
    },
    {
        "plugin_id": "90020",
        "min_confidence_code": 2,
        "reason": "Missing Anti-CSRF token - high priority",
    },
    {
        "plugin_id": "90035",
        "min_confidence_code": 2,
        "reason": "Server Side Include injection - critical",
    },
]

LOW_RISK_PATTERNS = [
    r".*\.css$", r".*\.js$", r".*\.map$", r".*\.woff\d?$",
    r".*\.ttf$", r".*\.png$", r".*\.jpg$", r".*\.svg$", r".*\.ico$",
]


# ============================================================================
# 误报过滤器主类
# ============================================================================

class FalsePositiveFilter:
    """
    S8.3 误报过滤器
    三级过滤机制减少安全扫描误报

    L1: 规则过滤 - 基于已知误报模式库
    L2: 重放验证 - 重新发送请求确认漏洞可复现
    L3: 置信度评分 - 多维度综合判定不确定项
    """

    def __init__(self, http_client: httpx.Client = None, base_url: str = "",
                 verify_ssl: bool = False):
        self.filtered_alerts: list[FilteredAlert] = []
        self.custom_false_rules: list[dict] = []
        self.custom_true_rules: list[dict] = []
        self._client = http_client or httpx.Client(verify=verify_ssl, timeout=15)
        self._base_url = base_url

    def filter(self, alerts: list[dict], enable_replay: bool = True,
               enable_confidence: bool = True) -> list[FilteredAlert]:
        """
        过滤告警列表

        Args:
            alerts: 原始告警列表
            enable_replay: 是否启用L2重放验证
            enable_confidence: 是否启用L3置信度评分

        Returns:
            FilteredAlert列表
        """
        self.filtered_alerts = []

        for alert in alerts:
            filtered = self._apply_rule_filter(alert)

            if filtered.verdict in (AlertVerdict.NEEDS_REVIEW, AlertVerdict.LIKELY_TRUE) \
               and enable_replay:
                filtered = self._apply_replay_filter(filtered)

            if filtered.verdict == AlertVerdict.NEEDS_REVIEW and enable_confidence:
                filtered = self._apply_confidence_filter(filtered)

            self.filtered_alerts.append(filtered)

        return self.filtered_alerts

    # L1 =====================================================================

    def _apply_rule_filter(self, alert: dict) -> FilteredAlert:
        """L1: 规则过滤"""
        filtered = FilteredAlert(original_alert=alert)

        # 1. 误报规则
        all_false_rules = FALSE_POSITIVE_RULES + self.custom_false_rules
        for rule in all_false_rules:
            if self._matches_rule(alert, rule):
                filtered.verdict = AlertVerdict.FALSE_POSITIVE
                filtered.filter_level = FilterLevel.RULE
                filtered.filter_reason = rule.get("reason", "Matches false positive rule")
                filtered.confidence = rule.get("confidence", 0.9)
                return filtered

        # 2. 真阳性规则
        all_true_rules = TRUE_POSITIVE_RULES + self.custom_true_rules
        for rule in all_true_rules:
            if self._matches_true_rule(alert, rule):
                filtered.verdict = AlertVerdict.TRUE_POSITIVE
                filtered.filter_level = FilterLevel.RULE
                filtered.filter_reason = rule.get("reason", "Matches known true positive pattern")
                filtered.confidence = 0.9
                return filtered

        # 3. 静态资源
        alert_url = str(alert.get("url", ""))
        for pattern in LOW_RISK_PATTERNS:
            if re.search(pattern, alert_url, re.IGNORECASE):
                filtered.verdict = AlertVerdict.FALSE_POSITIVE
                filtered.filter_level = FilterLevel.RULE
                filtered.filter_reason = f"Static resource URL: matches {pattern}"
                filtered.confidence = 0.85
                return filtered

        # 4. Informational + 低置信度
        risk = str(alert.get("risk", "")).lower()
        confidence_code = int(alert.get("confidence_code",
                              alert.get("confidenceCode", 2)))
        if risk == "informational" and confidence_code <= 1:
            filtered.verdict = AlertVerdict.LIKELY_FALSE
            filtered.filter_level = FilterLevel.RULE
            filtered.filter_reason = "Informational risk with low confidence"
            filtered.confidence = 0.75
            return filtered

        # 5. 未匹配
        filtered.verdict = AlertVerdict.NEEDS_REVIEW
        filtered.filter_level = FilterLevel.RULE
        filtered.confidence = 0.5
        return filtered

    # L2 =====================================================================

    def _apply_replay_filter(self, filtered: FilteredAlert) -> FilteredAlert:
        """L2: 重放验证 - 重新发送攻击请求确认可复现性"""
        alert = filtered.original_alert
        url = str(alert.get("url", ""))
        method = str(alert.get("method", "GET")).upper()
        attack = str(alert.get("attack", ""))
        evidence = str(alert.get("evidence", ""))

        if not url:
            filtered.filter_level = FilterLevel.REPLAY
            return filtered

        full_url = url
        if self._base_url and not url.startswith("http"):
            full_url = f"{self._base_url}{url}"

        max_attempts = 3
        replay_success = 0

        for attempt in range(max_attempts):
            try:
                if method == "GET" and attack:
                    sep = "&" if "?" in full_url else "?"
                    replay_url = f"{full_url}{sep}{attack}"
                    resp = self._client.get(replay_url)
                elif method == "POST":
                    resp = self._client.post(full_url,
                                            content=attack if attack else None)
                else:
                    resp = self._client.request(method, full_url)

                if resp.status_code < 400:
                    body = resp.text
                    if evidence and evidence in body:
                        replay_success += 1
                    elif not evidence and resp.status_code == 200:
                        replay_success += 1

            except Exception as e:
                logger.debug("Replay attempt %d failed for %s: %s", attempt + 1, url, e)

            if attempt < max_attempts - 1:
                time.sleep(0.5)

        filtered.replay_attempts = max_attempts
        filtered.replay_result = {
            "attempts": max_attempts,
            "successes": replay_success,
            "replay_rate": replay_success / max_attempts,
        }
        filtered.filter_level = FilterLevel.REPLAY

        if replay_success >= 2:
            filtered.verdict = AlertVerdict.LIKELY_TRUE
            filtered.confidence = 0.6 + 0.1 * replay_success
            filtered.filter_reason = f"Vulnerability reproducible ({replay_success}/{max_attempts} times)"
        elif replay_success == 1:
            filtered.verdict = AlertVerdict.NEEDS_REVIEW
            filtered.confidence = 0.5
            filtered.filter_reason = f"Vulnerability partially reproducible ({replay_success}/{max_attempts} times)"
        else:
            filtered.verdict = AlertVerdict.LIKELY_FALSE
            filtered.confidence = 0.7
            filtered.filter_reason = f"Vulnerability not reproducible (0/{max_attempts} times)"

        return filtered

    # L3 =====================================================================

    def _apply_confidence_filter(self, filtered: FilteredAlert) -> FilteredAlert:
        """
        L3: 多维度置信度评分

        评分维度：
        1. ZAP置信度(30%)
        2. 风险等级(25%)
        3. 可复现性(25%)
        4. 上下文相关性(20%)
        """
        alert = filtered.original_alert

        # 维度1: ZAP置信度
        confidence_code = int(alert.get("confidence_code",
                              alert.get("confidenceCode", 2)))
        zap_conf = min(confidence_code / 3.0, 1.0)

        # 维度2: 风险等级
        risk_map = {"informational": 0.1, "low": 0.3, "medium": 0.6, "high": 1.0}
        risk = str(alert.get("risk", "")).lower()
        risk_conf = risk_map.get(risk, 0.5)

        # 维度3: 可复现性
        replay_rate = filtered.replay_result.get("replay_rate", 0.0)

        # 维度4: 上下文相关性
        context_conf = self._assess_context_relevance(alert)

        # 加权综合
        weights = [0.30, 0.25, 0.25, 0.20]
        scores = [zap_conf, risk_conf, replay_rate, context_conf]
        final_confidence = sum(w * s for w, s in zip(weights, scores))

        filtered.filter_level = FilterLevel.CONFIDENCE
        filtered.confidence = round(final_confidence, 3)
        filtered.confidence_breakdown = {
            "zap_confidence": round(zap_conf, 3),
            "risk_level": round(risk_conf, 3),
            "replay_rate": round(replay_rate, 3),
            "context_relevance": round(context_conf, 3),
            "weights": dict(zip(["zap", "risk", "replay", "context"], weights)),
        }

        if final_confidence >= 0.7:
            filtered.verdict = AlertVerdict.LIKELY_TRUE
            filtered.filter_reason = f"High confidence ({final_confidence:.2f}): likely true positive"
        elif final_confidence <= 0.3:
            filtered.verdict = AlertVerdict.LIKELY_FALSE
            filtered.filter_reason = f"Low confidence ({final_confidence:.2f}): likely false positive"
        else:
            filtered.verdict = AlertVerdict.NEEDS_REVIEW
            filtered.filter_reason = f"Medium confidence ({final_confidence:.2f}): needs manual review"

        return filtered

    def _assess_context_relevance(self, alert: dict) -> float:
        """评估告警与业务上下文的相关性"""
        score = 0.5
        url = str(alert.get("url", ""))
        plugin_id = str(alert.get("plugin_id", alert.get("pluginId", "")))
        param = str(alert.get("param", ""))

        if "/api/" in url or "/v1/" in url or "/v2/" in url:
            score += 0.2
        if param and param not in ("", "None"):
            score += 0.15

        injection_plugins = {"40012", "40018", "40019", "40014", "40016",
                            "40009", "40010", "90020", "90035"}
        if plugin_id in injection_plugins:
            score += 0.15

        info_plugins = {"10038", "10021", "10020", "10017", "10019",
                       "10039", "10036", "10034"}
        if plugin_id in info_plugins:
            score -= 0.3

        return max(0.0, min(1.0, score))

    # ========================================================================
    # 规则匹配工具
    # ========================================================================

    def _matches_rule(self, alert: dict, rule: dict) -> bool:
        """检查告警是否匹配误报规则"""
        if "plugin_id" in rule:
            alert_plugin = str(alert.get("plugin_id",
                            alert.get("pluginId", "")))
            if alert_plugin == rule["plugin_id"]:
                return True

        if "pattern" in rule:
            alert_url = str(alert.get("url", ""))
            if rule["pattern"] in alert_url:
                return True

        if "evidence_pattern" in rule:
            alert_evidence = str(alert.get("evidence", ""))
            if rule["evidence_pattern"] in alert_evidence:
                return True

        if "param" in rule:
            alert_param = str(alert.get("param", ""))
            if rule["param"] in alert_param:
                return True

        return False

    def _matches_true_rule(self, alert: dict, rule: dict) -> bool:
        """检查告警是否匹配真阳性规则"""
        if "plugin_id" in rule:
            alert_plugin = str(alert.get("plugin_id",
                            alert.get("pluginId", "")))
            if alert_plugin == rule["plugin_id"]:
                min_conf = rule.get("min_confidence_code", 0)
                alert_conf = int(alert.get("confidence_code",
                               alert.get("confidenceCode", 0)))
                if alert_conf >= min_conf:
                    return True
        return False

    # ========================================================================
    # 自定义规则管理
    # ========================================================================

    def add_false_positive_rule(self, rule: dict):
        """添加自定义误报规则"""
        self.custom_false_rules.append(rule)

    def add_true_positive_rule(self, rule: dict):
        """添加自定义真阳性规则"""
        self.custom_true_rules.append(rule)

    def load_rules_from_file(self, rules_path: str):
        """从JSON文件加载规则"""
        import json
        with open(rules_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        for rule in data.get("false_positive_rules", []):
            self.custom_false_rules.append(rule)
        for rule in data.get("true_positive_rules", []):
            self.custom_true_rules.append(rule)

    # ========================================================================
    # 统计输出
    # ========================================================================

    def get_statistics(self) -> dict:
        """获取过滤统计"""
        total = len(self.filtered_alerts)
        by_verdict = {}
        by_level = {}
        for fa in self.filtered_alerts:
            by_verdict[fa.verdict.value] = by_verdict.get(fa.verdict.value, 0) + 1
            by_level[fa.filter_level.value] = by_level.get(fa.filter_level.value, 0) + 1

        true_positive_risks = {}
        for fa in self.filtered_alerts:
            if fa.verdict in (AlertVerdict.TRUE_POSITIVE, AlertVerdict.LIKELY_TRUE):
                risk = str(fa.original_alert.get("risk", "unknown")).lower()
                true_positive_risks[risk] = true_positive_risks.get(risk, 0) + 1

        return {
            "total": total,
            "true_positives": by_verdict.get("true_positive", 0),
            "likely_true": by_verdict.get("likely_true", 0),
            "false_positives": by_verdict.get("false_positive", 0),
            "likely_false": by_verdict.get("likely_false", 0),
            "needs_review": by_verdict.get("needs_review", 0),
            "by_filter_level": by_level,
            "filter_efficiency": round(
                (by_verdict.get("false_positive", 0) + by_verdict.get("likely_false", 0))
                / max(total, 1), 2
            ),
            "true_positive_risks": true_positive_risks,
        }

    def get_actionable_alerts(self) -> list[FilteredAlert]:
        """获取需要关注的告警（真阳性+大概率真阳性+需审查）"""
        return [fa for fa in self.filtered_alerts
                if fa.verdict in (
                    AlertVerdict.TRUE_POSITIVE,
                    AlertVerdict.LIKELY_TRUE,
                    AlertVerdict.NEEDS_REVIEW,
                )]
