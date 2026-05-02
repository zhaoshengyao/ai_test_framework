"""
S8.4 - 攻击链构建器
====================
将多个独立漏洞串联为攻击链，评估组合风险

专利点：攻击链智能构建
基于漏洞依赖图和攻击图理论：
1. 漏洞前置条件/后置条件建模
2. 条件传递实现漏洞串联
3. 可行性量化评估（每步成功率 × 组合衰减）
4. 自动发现单漏洞不显但组合后严重的风险
"""

import logging
from dataclasses import dataclass, field
from typing import Optional
from enum import Enum


logger = logging.getLogger(__name__)


# ============================================================================
# 数据结构
# ============================================================================

class VulnCategory(Enum):
    """漏洞类别"""
    INJECTION = "injection"
    AUTH_BYPASS = "auth_bypass"
    IDOR = "idor"
    INFO_DISCLOSURE = "info_disclosure"
    MISCONFIG = "misconfiguration"
    RATE_LIMIT = "rate_limit"
    XSS = "xss"
    CSRF = "csrf"
    SENSITIVE_DATA = "sensitive_data"
    PRICE_MANIP = "price_manipulation"
    CAPTCHA_BYPASS = "captcha_bypass"
    ID_ENUM = "id_enumeration"
    OTHER = "other"


class AttackComplexity(Enum):
    """攻击复杂度"""
    TRIVIAL = "trivial"      # 无需任何前置条件
    LOW = "low"              # 需要少量前置条件
    MEDIUM = "medium"        # 需要特定前置条件
    HIGH = "high"            # 需要复杂前置条件


@dataclass
class VulnNode:
    """漏洞节点（用于依赖图）"""
    vuln_id: str
    vuln_type: str           # BusinessVulnType value 或 plugin_id
    category: VulnCategory = VulnCategory.OTHER
    severity: str = "medium"
    endpoint: str = ""
    # 前置条件：利用此漏洞需要什么
    preconditions: list = field(default_factory=list)  # ["has_valid_id", "has_auth_token"]
    # 后置条件：此漏洞能获得什么
    postconditions: list = field(default_factory=list)  # ["can_access_other_data", "has_admin_role"]
    # 利用复杂度
    complexity: AttackComplexity = AttackComplexity.MEDIUM
    # 单步成功率
    success_rate: float = 0.8
    # 原始数据
    raw_data: dict = field(default_factory=dict)


@dataclass
class AttackStep:
    """攻击步骤"""
    step_id: str
    vuln_id: str
    vuln_type: str
    action: str
    gain: str
    required_access: str = ""
    success_rate: float = 0.8
    complexity: AttackComplexity = AttackComplexity.MEDIUM


@dataclass
class AttackChain:
    """攻击链"""
    chain_id: str
    name: str
    steps: list = field(default_factory=list)
    overall_risk: str = "medium"
    impact: str = ""
    feasibility: float = 0.5
    description: str = ""
    # 可行性量化
    combined_success_rate: float = 0.0
    risk_score: float = 0.0
    # 漏洞类别路径
    category_path: list = field(default_factory=list)


# ============================================================================
# 攻击链模板
# ============================================================================

CHAIN_TEMPLATES = [
    {
        "name": "IDOR -> Sensitive Data Exposure",
        "required_categories": [VulnCategory.IDOR, VulnCategory.SENSITIVE_DATA],
        "steps": [
            {
                "category": VulnCategory.IDOR,
                "action": "Access other user's resource via IDOR",
                "gain": "Obtain other user's resource IDs and data",
                "precondition": "has_valid_id",
                "postcondition": "has_other_user_data",
            },
            {
                "category": VulnCategory.SENSITIVE_DATA,
                "action": "Extract sensitive data from accessible resources",
                "gain": "Large-scale sensitive data exposure",
                "precondition": "has_other_user_data",
                "postcondition": "mass_data_breach",
            },
        ],
        "overall_risk": "critical",
        "impact": "Mass data breach affecting all users",
    },
    {
        "name": "Rate Limit Missing -> ID Enumeration -> Account Takeover",
        "required_categories": [VulnCategory.RATE_LIMIT, VulnCategory.ID_ENUM],
        "steps": [
            {
                "category": VulnCategory.RATE_LIMIT,
                "action": "Unlimited login attempts without rate limiting",
                "gain": "Bypass brute-force protection",
                "precondition": "has_login_endpoint",
                "postcondition": "can_brute_force",
            },
            {
                "category": VulnCategory.ID_ENUM,
                "action": "Enumerate valid usernames via response differences",
                "gain": "List of valid account identifiers",
                "precondition": "can_brute_force",
                "postcondition": "has_valid_accounts",
            },
        ],
        "overall_risk": "high",
        "impact": "Account brute-force and takeover",
    },
    {
        "name": "Captcha Bypass -> Automated Operations",
        "required_categories": [VulnCategory.CAPTCHA_BYPASS],
        "steps": [
            {
                "category": VulnCategory.CAPTCHA_BYPASS,
                "action": "Bypass CAPTCHA protection",
                "gain": "Automated operation capability",
                "precondition": "has_captcha_endpoint",
                "postcondition": "can_automate",
            },
        ],
        "overall_risk": "high",
        "impact": "Automated mass operations (registration, data scraping)",
    },
    {
        "name": "Info Disclosure -> Auth Bypass -> IDOR",
        "required_categories": [VulnCategory.INFO_DISCLOSURE, VulnCategory.AUTH_BYPASS, VulnCategory.IDOR],
        "steps": [
            {
                "category": VulnCategory.INFO_DISCLOSURE,
                "action": "Extract system information and internal IDs",
                "gain": "Internal system knowledge and IDs",
                "precondition": "has_api_access",
                "postcondition": "has_internal_ids",
            },
            {
                "category": VulnCategory.AUTH_BYPASS,
                "action": "Use disclosed info to bypass authentication",
                "gain": "Elevated access privileges",
                "precondition": "has_internal_ids",
                "postcondition": "has_elevated_access",
            },
            {
                "category": VulnCategory.IDOR,
                "action": "Access resources with elevated privileges",
                "gain": "Full data access across all users",
                "precondition": "has_elevated_access",
                "postcondition": "full_data_access",
            },
        ],
        "overall_risk": "critical",
        "impact": "Complete system compromise and data breach",
    },
    {
        "name": "XSS -> CSRF -> Account Takeover",
        "required_categories": [VulnCategory.XSS, VulnCategory.CSRF],
        "steps": [
            {
                "category": VulnCategory.XSS,
                "action": "Inject malicious script via XSS vulnerability",
                "gain": "Execute arbitrary JavaScript in victim's browser",
                "precondition": "has_input_field",
                "postcondition": "can_execute_js",
            },
            {
                "category": VulnCategory.CSRF,
                "action": "Forge requests on behalf of victim via CSRF",
                "gain": "Perform actions as the victim user",
                "precondition": "can_execute_js",
                "postcondition": "can_act_as_victim",
            },
        ],
        "overall_risk": "critical",
        "impact": "Full account takeover via chained client-side attacks",
    },
    {
        "name": "Price Manipulation -> Financial Loss",
        "required_categories": [VulnCategory.PRICE_MANIP],
        "steps": [
            {
                "category": VulnCategory.PRICE_MANIP,
                "action": "Modify price/amount in payment request",
                "gain": "Purchase at manipulated price (0 or negative)",
                "precondition": "has_payment_endpoint",
                "postcondition": "financial_loss",
            },
        ],
        "overall_risk": "critical",
        "impact": "Direct financial loss from price manipulation",
    },
]

# 漏洞类型到类别的映射
VULN_TYPE_TO_CATEGORY = {
    "idor": VulnCategory.IDOR,
    "price_manip": VulnCategory.PRICE_MANIP,
    "price_manipulation": VulnCategory.PRICE_MANIP,
    "id_enum": VulnCategory.ID_ENUM,
    "captcha_bypass": VulnCategory.CAPTCHA_BYPASS,
    "rate_limit": VulnCategory.RATE_LIMIT,
    "sensitive_data": VulnCategory.SENSITIVE_DATA,
    "injection": VulnCategory.INJECTION,
    "sql_injection": VulnCategory.INJECTION,
    "xss": VulnCategory.XSS,
    "csrf": VulnCategory.CSRF,
    "auth_bypass": VulnCategory.AUTH_BYPASS,
    "info_disclosure": VulnCategory.INFO_DISCLOSURE,
    "misconfiguration": VulnCategory.MISCONFIG,
    # ZAP plugin_id 映射
    "40012": VulnCategory.XSS,
    "40018": VulnCategory.INJECTION,
    "40019": VulnCategory.INJECTION,
    "90020": VulnCategory.CSRF,
    "90035": VulnCategory.INJECTION,
    "10038": VulnCategory.MISCONFIG,
    "10021": VulnCategory.MISCONFIG,
}

# 严重度分值
SEVERITY_SCORES = {
    "critical": 100,
    "high": 70,
    "medium": 40,
    "low": 10,
    "informational": 5,
}

# 复杂度衰减因子
COMPLEXITY_DECAY = {
    AttackComplexity.TRIVIAL: 1.0,
    AttackComplexity.LOW: 0.9,
    AttackComplexity.MEDIUM: 0.7,
    AttackComplexity.HIGH: 0.5,
}


# ============================================================================
# 攻击链构建器主类
# ============================================================================

class AttackChainBuilder:
    """
    S8.4 攻击链构建器
    将独立漏洞串联成攻击路径，评估组合风险

    核心算法：
    1. 漏洞建模：为每个漏洞建立前置/后置条件
    2. 依赖图构建：基于条件传递关系构建有向图
    3. 路径搜索：在依赖图中搜索可达的攻击路径
    4. 可行性量化：每步成功率 × 复杂度衰减 = 链可行性
    5. 风险评分：严重度 × 可行性 × 衰减 = 综合风险
    """

    def __init__(self):
        self.chains: list[AttackChain] = []
        self.vuln_nodes: list[VulnNode] = []
        self._vuln_graph: dict[str, list[str]] = {}  # adjacency list

    def build_chains(self, vulnerabilities: list[dict]) -> list[AttackChain]:
        """
        从漏洞列表构建攻击链

        Args:
            vulnerabilities: 漏洞列表（ZAP告警或业务安全检测结果）

        Returns:
            AttackChain列表
        """
        self.chains = []
        self.vuln_nodes = []

        # Step 1: 漏洞建模
        self._model_vulnerabilities(vulnerabilities)

        # Step 2: 构建依赖图
        self._build_dependency_graph()

        # Step 3: 基于模板构建攻击链
        template_chains = self._build_from_templates()
        self.chains.extend(template_chains)

        # Step 4: 自动发现新的攻击路径
        auto_chains = self._discover_chains()
        self.chains.extend(auto_chains)

        # Step 5: 可行性量化
        for chain in self.chains:
            self._quantify_chain(chain)

        # 去重
        self.chains = self._deduplicate_chains(self.chains)

        return self.chains

    # ========================================================================
    # Step 1: 漏洞建模
    # ========================================================================

    def _model_vulnerabilities(self, vulnerabilities: list[dict]):
        """为每个漏洞建立前置/后置条件"""
        for i, vuln in enumerate(vulnerabilities):
            vtype = vuln.get("vuln_type", vuln.get("plugin_id", "unknown"))
            vid = vuln.get("alert_id", vuln.get("check_id", f"VULN-{i+1:03d}"))

            category = VULN_TYPE_TO_CATEGORY.get(str(vtype), VulnCategory.OTHER)
            severity = str(vuln.get("risk", vuln.get("severity", "medium"))).lower()

            # 推断前置/后置条件
            preconditions, postconditions = self._infer_conditions(vtype, vuln)

            # 推断利用复杂度
            complexity = self._infer_complexity(vtype, vuln)

            # 推断成功率
            success_rate = self._infer_success_rate(vtype, severity, vuln)

            node = VulnNode(
                vuln_id=vid,
                vuln_type=str(vtype),
                category=category,
                severity=severity,
                endpoint=vuln.get("url", vuln.get("endpoint", "")),
                preconditions=preconditions,
                postconditions=postconditions,
                complexity=complexity,
                success_rate=success_rate,
                raw_data=vuln,
            )
            self.vuln_nodes.append(node)

    def _infer_conditions(self, vtype: str, vuln: dict) -> tuple[list[str], list[str]]:
        """推断漏洞的前置/后置条件"""
        vtype_str = str(vtype).lower()
        pre = []
        post = []

        if vtype_str == "idor":
            pre = ["has_valid_id", "has_auth_token"]
            post = ["can_access_other_data", "has_other_user_ids"]
        elif vtype_str in ("price_manip", "price_manipulation"):
            pre = ["has_payment_endpoint", "has_auth_token"]
            post = ["can_modify_price", "financial_loss"]
        elif vtype_str == "id_enum":
            pre = ["has_id_endpoint"]
            post = ["has_valid_accounts", "can_brute_force"]
        elif vtype_str == "captcha_bypass":
            pre = ["has_captcha_endpoint"]
            post = ["can_automate", "can_brute_force"]
        elif vtype_str == "rate_limit":
            pre = ["has_api_access"]
            post = ["can_brute_force", "can_flood"]
        elif vtype_str in ("sensitive_data",):
            pre = ["has_data_access"]
            post = ["has_sensitive_info", "mass_data_breach"]
        elif vtype_str in ("40012", "xss"):
            pre = ["has_input_field"]
            post = ["can_execute_js", "can_steal_session"]
        elif vtype_str in ("40018", "40019", "injection", "sql_injection"):
            pre = ["has_input_field", "has_db_access"]
            post = ["can_extract_data", "can_modify_db"]
        elif vtype_str == "90020" or vtype_str == "csrf":
            pre = ["has_session", "has_form"]
            post = ["can_act_as_victim"]
        elif vtype_str in ("10038", "10021", "10020", "10017", "10019", "10039"):
            pre = ["has_http_access"]
            post = ["has_server_info"]
        else:
            pre = ["has_access"]
            post = ["has_exploited"]

        return pre, post

    def _infer_complexity(self, vtype: str, vuln: dict) -> AttackComplexity:
        """推断利用复杂度"""
        vtype_str = str(vtype).lower()

        if vtype_str in ("rate_limit", "id_enum", "captcha_bypass"):
            return AttackComplexity.TRIVIAL
        elif vtype_str in ("idor", "price_manip", "price_manipulation", "sensitive_data"):
            return AttackComplexity.LOW
        elif vtype_str in ("xss", "40012", "csrf", "90020"):
            return AttackComplexity.MEDIUM
        elif vtype_str in ("injection", "40018", "40019", "auth_bypass"):
            return AttackComplexity.HIGH
        else:
            return AttackComplexity.MEDIUM

    def _infer_success_rate(self, vtype: str, severity: str, vuln: dict) -> float:
        """推断单步成功率"""
        # 基础成功率
        base_rate = {
            "critical": 0.95,
            "high": 0.85,
            "medium": 0.7,
            "low": 0.5,
            "informational": 0.3,
        }.get(severity, 0.6)

        # ZAP置信度修正
        confidence_code = int(vuln.get("confidence_code",
                              vuln.get("confidenceCode", 2)))
        if confidence_code >= 3:
            base_rate = min(1.0, base_rate + 0.1)
        elif confidence_code <= 1:
            base_rate = max(0.1, base_rate - 0.2)

        return round(base_rate, 2)

    # ========================================================================
    # Step 2: 构建依赖图
    # ========================================================================

    def _build_dependency_graph(self):
        """
        基于条件传递构建漏洞依赖图

        如果 漏洞A的后置条件 ⊇ 漏洞B的前置条件 → A → B (A可通往B)
        """
        self._vuln_graph = {}

        # 为每个节点初始化邻接表
        for node in self.vuln_nodes:
            self._vuln_graph[node.vuln_id] = []

        # 构建边：条件传递
        for i, node_a in enumerate(self.vuln_nodes):
            for j, node_b in enumerate(self.vuln_nodes):
                if i == j:
                    continue

                # 检查条件匹配
                post_set = set(node_a.postconditions)
                pre_set = set(node_b.preconditions)

                # 如果A的后置条件能满足B的部分前置条件
                overlap = post_set & pre_set
                if overlap:
                    self._vuln_graph[node_a.vuln_id].append(
                        (node_b.vuln_id, list(overlap))
                    )

    # ========================================================================
    # Step 3: 基于模板构建攻击链
    # ========================================================================

    def _build_from_templates(self) -> list[AttackChain]:
        """基于预定义模板构建攻击链"""
        chains = []

        # 按类别分组漏洞
        vuln_by_category: dict[VulnCategory, list[VulnNode]] = {}
        for node in self.vuln_nodes:
            if node.category not in vuln_by_category:
                vuln_by_category[node.category] = []
            vuln_by_category[node.category].append(node)

        for i, template in enumerate(CHAIN_TEMPLATES):
            # 检查模板所需的所有类别是否都有漏洞
            required = template.get("required_categories", [])
            available = all(cat in vuln_by_category for cat in required)

            if not available:
                continue

            # 构建步骤
            steps = []
            for step_def in template.get("steps", []):
                cat = step_def.get("category")
                if cat in vuln_by_category and vuln_by_category[cat]:
                    node = vuln_by_category[cat][0]
                    steps.append(AttackStep(
                        step_id=f"STEP-{len(steps)+1:03d}",
                        vuln_id=node.vuln_id,
                        vuln_type=node.vuln_type,
                        action=step_def.get("action", ""),
                        gain=step_def.get("gain", ""),
                        success_rate=node.success_rate,
                        complexity=node.complexity,
                    ))

            if len(steps) == len(template.get("steps", [])):
                chain = AttackChain(
                    chain_id=f"CHAIN-T{i+1:03d}",
                    name=template.get("name", ""),
                    steps=steps,
                    overall_risk=template.get("overall_risk", "medium"),
                    impact=template.get("impact", ""),
                    description=f"Template chain: {' -> '.join(s.gain for s in steps)}",
                    category_path=[s.vuln_type for s in steps],
                )
                chains.append(chain)

        return chains

    # ========================================================================
    # Step 4: 自动发现攻击路径
    # ========================================================================

    def _discover_chains(self) -> list[AttackChain]:
        """
        在依赖图中自动发现攻击路径

        使用DFS搜索所有可达路径（最长5步）
        过滤掉单步路径（单漏洞不成链）和过短路径
        """
        chains = []
        max_depth = 5

        # 从每个节点出发搜索路径
        for start_node in self.vuln_nodes:
            paths = self._dfs_paths(start_node.vuln_id, max_depth)

            for path in paths:
                if len(path) < 2:
                    continue  # 单漏洞不成链

                # 检查是否已被模板覆盖
                path_set = set(n.vuln_id for n in path)
                already_covered = False
                for existing_chain in self.chains:
                    existing_set = set(s.vuln_id for s in existing_chain.steps)
                    if path_set == existing_set:
                        already_covered = True
                        break

                if already_covered:
                    continue

                # 构建攻击链
                steps = []
                for k, node in enumerate(path):
                    steps.append(AttackStep(
                        step_id=f"STEP-{k+1:03d}",
                        vuln_id=node.vuln_id,
                        vuln_type=node.vuln_type,
                        action=f"Exploit {node.vuln_type} on {node.endpoint}",
                        gain=", ".join(node.postconditions),
                        success_rate=node.success_rate,
                        complexity=node.complexity,
                    ))

                # 推断整体风险
                max_severity = max(
                    SEVERITY_SCORES.get(n.severity, 40) for n in path
                )
                if max_severity >= 70:
                    overall_risk = "high"
                elif max_severity >= 40:
                    overall_risk = "medium"
                else:
                    overall_risk = "low"

                # 多漏洞组合通常提升风险等级
                if len(path) >= 3 and overall_risk == "high":
                    overall_risk = "critical"

                chain = AttackChain(
                    chain_id=f"CHAIN-A{len(chains)+1:03d}",
                    name=f"Auto-discovered: {' -> '.join(n.vuln_type for n in path)}",
                    steps=steps,
                    overall_risk=overall_risk,
                    impact=f"Chained exploitation of {len(path)} vulnerabilities",
                    description=f"Auto chain: {' -> '.join(s.gain for s in steps)}",
                    category_path=[n.vuln_type for n in path],
                )
                chains.append(chain)

        return chains

    def _dfs_paths(self, start_id: str, max_depth: int) -> list[list[VulnNode]]:
        """DFS搜索从start_id出发的所有路径"""
        id_to_node = {n.vuln_id: n for n in self.vuln_nodes}
        all_paths = []

        def _dfs(current_id: str, path: list[str], depth: int):
            if depth > max_depth:
                return

            # 记录当前路径（至少2个节点）
            if len(path) >= 2:
                all_paths.append([id_to_node[pid] for pid in path if pid in id_to_node])

            # 继续搜索
            neighbors = self._vuln_graph.get(current_id, [])
            for neighbor_id, _ in neighbors:
                if neighbor_id not in path:  # 避免环路
                    _dfs(neighbor_id, path + [neighbor_id], depth + 1)

        _dfs(start_id, [start_id], 1)
        return all_paths

    # ========================================================================
    # Step 5: 可行性量化
    # ========================================================================

    def _quantify_chain(self, chain: AttackChain):
        """
        量化攻击链可行性

        公式：
        combined_success_rate = product(step.success_rate * complexity_decay)
        risk_score = severity_score * combined_success_rate * step_count_bonus
        """
        if not chain.steps:
            chain.combined_success_rate = 0.0
            chain.risk_score = 0.0
            chain.feasibility = 0.0
            return

        # 每步成功率 × 复杂度衰减
        step_rates = []
        for step in chain.steps:
            decay = COMPLEXITY_DECAY.get(step.complexity, 0.7)
            step_rates.append(step.success_rate * decay)

        # 组合成功率：连乘（每步都成功才能完成整条链）
        combined_rate = 1.0
        for rate in step_rates:
            combined_rate *= rate

        chain.combined_success_rate = round(combined_rate, 4)

        # 风险评分
        severity_score = SEVERITY_SCORES.get(chain.overall_risk, 40)
        step_count = len(chain.steps)

        # 多步组合有额外风险加成
        step_bonus = 1.0 + 0.15 * max(0, step_count - 1)

        chain.risk_score = round(severity_score * combined_rate * step_bonus, 2)

        # 可行性
        if combined_rate >= 0.5:
            chain.feasibility = round(combined_rate, 3)
        elif combined_rate >= 0.2:
            chain.feasibility = round(combined_rate * 0.8, 3)
        else:
            chain.feasibility = round(combined_rate * 0.5, 3)

    # ========================================================================
    # 组合风险评估
    # ========================================================================

    def assess_combined_risk(self, chains: list[AttackChain] = None) -> dict:
        """
        评估组合风险

        Returns:
            风险评估结果
        """
        target_chains = chains or self.chains

        if not target_chains:
            return {
                "total_chains": 0,
                "max_risk_score": 0,
                "overall_risk_level": "none",
                "critical_chains": 0,
                "high_chains": 0,
                "recommendations": [],
            }

        max_score = max(c.risk_score for c in target_chains) if target_chains else 0
        critical_chains = sum(1 for c in target_chains if c.overall_risk == "critical")
        high_chains = sum(1 for c in target_chains if c.overall_risk == "high")

        # 综合风险等级
        if max_score >= 70 or critical_chains > 0:
            overall_level = "critical"
        elif max_score >= 40 or high_chains > 0:
            overall_level = "high"
        elif max_score >= 20:
            overall_level = "medium"
        else:
            overall_level = "low"

        # 生成建议
        recommendations = self._generate_recommendations(target_chains)

        return {
            "total_chains": len(target_chains),
            "max_risk_score": round(max_score, 1),
            "overall_risk_level": overall_level,
            "critical_chains": critical_chains,
            "high_chains": high_chains,
            "medium_chains": sum(1 for c in target_chains if c.overall_risk == "medium"),
            "low_chains": sum(1 for c in target_chains if c.overall_risk == "low"),
            "average_feasibility": round(
                sum(c.feasibility for c in target_chains) / len(target_chains), 3
            ),
            "recommendations": recommendations,
        }

    def _generate_recommendations(self, chains: list[AttackChain]) -> list[dict]:
        """基于攻击链生成修复建议"""
        recommendations = []

        # 按链风险排序
        sorted_chains = sorted(chains, key=lambda c: c.risk_score, reverse=True)

        for chain in sorted_chains[:5]:  # 最多5条建议
            # 建议修复链中最容易修复的漏洞（复杂度最低的步骤）
            easiest_step = min(chain.steps, key=lambda s: COMPLEXITY_DECAY.get(s.complexity, 0.7))

            rec = {
                "chain": chain.name,
                "risk_score": chain.risk_score,
                "priority": "P0" if chain.overall_risk == "critical" else
                           "P1" if chain.overall_risk == "high" else "P2",
                "break_at": easiest_step.vuln_type,
                "action": f"Fix {easiest_step.vuln_type} vulnerability to break this attack chain",
                "impact": f"Reduces chain feasibility from {chain.feasibility:.2f} to 0",
            }
            recommendations.append(rec)

        return recommendations

    # ========================================================================
    # 去重
    # ========================================================================

    def _deduplicate_chains(self, chains: list[AttackChain]) -> list[AttackChain]:
        """去除重复的攻击链（相同漏洞组合）"""
        seen = set()
        unique = []

        for chain in chains:
            # 用漏洞ID集合作为指纹
            vuln_ids = tuple(sorted(s.vuln_id for s in chain.steps))
            if vuln_ids not in seen:
                seen.add(vuln_ids)
                unique.append(chain)

        return unique

    # ========================================================================
    # 可视化输出
    # ========================================================================

    def to_dependency_graph_dict(self) -> dict:
        """导出依赖图（用于可视化）"""
        nodes = []
        edges = []

        for node in self.vuln_nodes:
            nodes.append({
                "id": node.vuln_id,
                "type": node.vuln_type,
                "category": node.category.value,
                "severity": node.severity,
            })

        for src_id, neighbors in self._vuln_graph.items():
            for dst_id, conditions in neighbors:
                edges.append({
                    "source": src_id,
                    "target": dst_id,
                    "conditions": conditions,
                })

        return {"nodes": nodes, "edges": edges}

    def get_chain_summary(self) -> list[dict]:
        """获取攻击链摘要列表"""
        return [
            {
                "chain_id": c.chain_id,
                "name": c.name,
                "steps": len(c.steps),
                "risk": c.overall_risk,
                "risk_score": c.risk_score,
                "feasibility": c.feasibility,
                "combined_success_rate": c.combined_success_rate,
            }
            for c in sorted(self.chains, key=lambda c: c.risk_score, reverse=True)
        ]
