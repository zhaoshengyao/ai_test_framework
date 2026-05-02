"""
S1.4 - 权重配置器
==================
评估权重配置：手动配置 > 项目类型预设 > 默认值
"""

from dataclasses import dataclass
from typing import Optional

from .config_parser import EvaluationWeights


@dataclass
class WeightConfigResult:
    """权重配置结果"""
    weights: EvaluationWeights
    source: str           # manual / preset / default
    project_type: str     # 关联的项目类型
    is_valid: bool        # 权重校验结果


class WeightConfigurator:
    """
    S1.4 权重配置器
    按优先级确定评估权重，校验合法性
    """

    def configure(
        self,
        manual_weights: Optional[dict] = None,
        project_type: str = "internal",
    ) -> WeightConfigResult:
        """
        配置评估权重

        优先级：
        1. manual_weights 非空 → 手动配置
        2. project_type 在预设中 → 项目类型预设
        3. 默认值 internal(55/25/10/10)

        Args:
            manual_weights: 手动指定的权重字典
            project_type: 项目类型

        Returns:
            WeightConfigResult 权重配置结果
        """
        # 1. 手动配置
        if manual_weights:
            weights = EvaluationWeights(**manual_weights)
            is_valid = weights.validate()
            return WeightConfigResult(
                weights=weights,
                source="manual",
                project_type=project_type,
                is_valid=is_valid,
            )

        # 2. 项目类型预设
        if project_type in EvaluationWeights.PRESETS:
            weights = EvaluationWeights.from_preset(project_type)
            return WeightConfigResult(
                weights=weights,
                source="preset",
                project_type=project_type,
                is_valid=True,
            )

        # 3. 默认值
        weights = EvaluationWeights()  # 默认55/25/10/10
        return WeightConfigResult(
            weights=weights,
            source="default",
            project_type=project_type,
            is_valid=True,
        )

    def validate_and_report(self, weights: EvaluationWeights) -> dict:
        """
        校验权重并生成报告

        Returns:
            包含校验结果和详细信息的字典
        """
        total = weights.functional + weights.api + weights.performance + weights.security
        is_valid = abs(total - 1.0) < 0.01

        report = {
            "is_valid": is_valid,
            "total": round(total, 4),
            "weights": weights.to_dict(),
            "warnings": [],
        }

        if not is_valid:
            report["warnings"].append(
                f"权重之和为{total:.4f}，应为1.0，差异={abs(total-1.0):.4f}"
            )

        # 检查极端权重
        for dim, val in weights.to_dict().items():
            if val > 0.7:
                report["warnings"].append(
                    f"{dim}权重{val}过高(>0.7)，可能导致其他维度被忽略"
                )
            if val < 0.05:
                report["warnings"].append(
                    f"{dim}权重{val}过低(<0.05)，该维度评估基本无效"
                )

        return report
