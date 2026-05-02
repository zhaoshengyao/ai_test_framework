"""
S2.1 - 策略生成器
==================
项目类型 × 风险等级 → 策略矩阵，各域 enabled/depth/focus 配置
"""

from dataclasses import dataclass, field
from typing import Optional
from enum import Enum


class TestDepth(Enum):
    """测试深度"""
    SMOKE = "smoke"         # 冒烟测试
    SANITY = "sanity"       # 基础验证
    REGRESSION = "regression"  # 回归测试
    COMPREHENSIVE = "comprehensive"  # 全面测试


@dataclass
class DomainStrategy:
    """单域测试策略"""
    enabled: bool = True
    depth: TestDepth = TestDepth.REGRESSION
    focus: list = field(default_factory=list)  # 重点关注区域


@dataclass
class TestStrategy:
    """完整测试策略"""
    functional: DomainStrategy = field(default_factory=lambda: DomainStrategy(enabled=True, depth=TestDepth.REGRESSION))
    api: DomainStrategy = field(default_factory=lambda: DomainStrategy(enabled=True, depth=TestDepth.REGRESSION))
    performance: DomainStrategy = field(default_factory=lambda: DomainStrategy(enabled=False, depth=TestDepth.SMOKE))
    security: DomainStrategy = field(default_factory=lambda: DomainStrategy(enabled=False, depth=TestDepth.SMOKE))
    parallel_groups: list = field(default_factory=list)  # 可并行执行的组
    mutual_exclusions: list = field(default_factory=list)  # 互斥约束


# 项目类型 × 风险等级 → 策略矩阵
STRATEGY_MATRIX = {
    "internal": {
        "low": {"functional": {"depth": "regression"}, "api": {"depth": "sanity"}, "performance": {"enabled": False}, "security": {"enabled": False}},
        "medium": {"functional": {"depth": "regression"}, "api": {"depth": "regression"}, "performance": {"depth": "smoke"}, "security": {"enabled": False}},
        "high": {"functional": {"depth": "comprehensive"}, "api": {"depth": "regression"}, "performance": {"depth": "sanity"}, "security": {"depth": "smoke"}},
    },
    "external": {
        "low": {"functional": {"depth": "regression"}, "api": {"depth": "regression"}, "performance": {"depth": "smoke"}, "security": {"depth": "smoke"}},
        "medium": {"functional": {"depth": "comprehensive"}, "api": {"depth": "regression"}, "performance": {"depth": "sanity"}, "security": {"depth": "sanity"}},
        "high": {"functional": {"depth": "comprehensive"}, "api": {"depth": "comprehensive"}, "performance": {"depth": "regression"}, "security": {"depth": "regression"}},
    },
    "saas": {
        "low": {"functional": {"depth": "regression"}, "api": {"depth": "regression"}, "performance": {"depth": "sanity"}, "security": {"depth": "sanity"}},
        "medium": {"functional": {"depth": "comprehensive"}, "api": {"depth": "comprehensive"}, "performance": {"depth": "regression"}, "security": {"depth": "regression"}},
        "high": {"functional": {"depth": "comprehensive"}, "api": {"depth": "comprehensive"}, "performance": {"depth": "comprehensive"}, "security": {"depth": "comprehensive"}},
    },
    "financial": {
        "low": {"functional": {"depth": "regression"}, "api": {"depth": "regression"}, "performance": {"depth": "sanity"}, "security": {"depth": "regression"}},
        "medium": {"functional": {"depth": "comprehensive"}, "api": {"depth": "comprehensive"}, "performance": {"depth": "regression"}, "security": {"depth": "comprehensive"}},
        "high": {"functional": {"depth": "comprehensive"}, "api": {"depth": "comprehensive"}, "performance": {"depth": "comprehensive"}, "security": {"depth": "comprehensive"}},
    },
}


class StrategyGenerator:
    """
    S2.1 策略生成器
    根据项目类型和风险等级生成测试策略
    """

    def generate(self, project_type: str, risk_level: str = "medium") -> TestStrategy:
        """
        生成测试策略

        Args:
            project_type: 项目类型
            risk_level: 风险等级 low/medium/high

        Returns:
            TestStrategy 测试策略
        """
        matrix = STRATEGY_MATRIX.get(project_type, STRATEGY_MATRIX["internal"])
        domain_configs = matrix.get(risk_level, matrix["medium"])

        strategy = TestStrategy()

        # 映射各域策略
        for domain_name, config in domain_configs.items():
            domain = DomainStrategy(
                enabled=config.get("enabled", True),
                depth=TestDepth(config.get("depth", "regression")),
                focus=config.get("focus", []),
            )
            setattr(strategy, domain_name, domain)

        # 设置并行组：S5(UI)和S6(API)可并行
        strategy.parallel_groups = [
            ["S5", "S6"],  # UI和接口并行
        ]

        # 互斥约束：S7和S8不应同时运行（资源竞争）
        strategy.mutual_exclusions = [
            ["S7", "S8"],  # 性能和安全互斥
        ]

        return strategy

    def to_dict(self, strategy: TestStrategy) -> dict:
        """策略转字典（用于序列化）"""
        result = {}
        for domain_name in ["functional", "api", "performance", "security"]:
            domain = getattr(strategy, domain_name)
            result[domain_name] = {
                "enabled": domain.enabled,
                "depth": domain.depth.value,
                "focus": domain.focus,
            }
        result["parallel_groups"] = strategy.parallel_groups
        result["mutual_exclusions"] = strategy.mutual_exclusions
        return result
