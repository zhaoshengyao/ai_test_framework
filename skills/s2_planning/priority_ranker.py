"""
S2.3 - 优先级排序器
====================
三因子加权：原始优先级40% + 变更关联30% + 风险30%
"""

from dataclasses import dataclass


@dataclass
class PriorityRankingConfig:
    """排序权重配置"""
    original_weight: float = 0.40    # 原始优先级权重
    change_weight: float = 0.30      # 变更关联权重
    risk_weight: float = 0.30        # 风险权重


class PriorityRanker:
    """
    S2.3 优先级排序器
    基于三因子加权对需求/用例进行优先级排序
    """

    def __init__(self, config: PriorityRankingConfig = None):
        self.config = config or PriorityRankingConfig()

    def rank(self, items: list, context: dict = None) -> list:
        """
        对需求/用例进行优先级排序

        Args:
            items: 待排序项列表，每项需包含 priority/change_related/risk_score
            context: 额外上下文（变更信息等）

        Returns:
            按优先级从高到低排序的列表
        """
        context = context or {}
        scored_items = []

        for item in items:
            score = self._calculate_score(item, context)
            scored_items.append((score, item))

        # 按分数降序排序
        scored_items.sort(key=lambda x: x[0], reverse=True)
        return [item for _, item in scored_items]

    def _calculate_score(self, item, context: dict) -> float:
        """
        计算综合优先级分数

        三因子：
        1. 原始优先级（P0=1.0, P1=0.6, P2=0.3）
        2. 变更关联（关联=1.0, 不关联=0.0）
        3. 风险评分（0.0~1.0）
        """
        # 原始优先级
        priority = self._get_field(item, "priority", "P1")
        priority_scores = {"P0": 1.0, "P1": 0.6, "P2": 0.3}
        p_score = priority_scores.get(priority, 0.5)

        # 变更关联
        change_related = self._get_field(item, "change_related", False)
        c_score = 1.0 if change_related else 0.0

        # 风险评分
        risk_score = self._get_field(item, "risk_score", 0.5)

        # 加权计算
        total = (
            p_score * self.config.original_weight
            + c_score * self.config.change_weight
            + risk_score * self.config.risk_weight
        )
        return round(total, 4)

    def _get_field(self, item, field_name, default):
        """从对象或字典获取字段"""
        if hasattr(item, field_name):
            val = getattr(item, field_name)
            if hasattr(val, "value"):
                return val.value
            return val
        if isinstance(item, dict):
            return item.get(field_name, default)
        return default
