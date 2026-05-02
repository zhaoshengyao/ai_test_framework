"""
S1.3 - 项目分类器
==================
根据配置和URL关键词自动推断项目类型，映射默认评估权重
"""

from dataclasses import dataclass
from typing import Optional


# URL关键词 → 项目类型映射
URL_KEYWORD_MAP = {
    "internal": ["内网", "intranet", "internal", "admin", "backstage", "后台", "管理"],
    "external": ["www", "api", "开放", "open", "partner", "合作方"],
    "saas": ["saas", "cloud", "租户", "tenant", "多租户", "订阅", "subscription"],
    "financial": ["pay", "bank", "fund", "trade", "支付", "银行", "基金", "交易", "清算"],
}


@dataclass
class ProjectClassification:
    """项目分类结果"""
    project_type: str           # internal / external / saas / financial
    confidence: float           # 置信度 0.0~1.0
    detection_method: str       # explicit / url_keyword / default
    matched_keywords: list      # 匹配的关键词
    recommended_weights: dict   # 推荐的评估权重


class ProjectClassifier:
    """
    S1.3 项目分类器
    自动推断项目类型，支持显式配置、URL关键词推断和默认值
    """

    def classify(self, project_type: Optional[str], base_url: str = "") -> ProjectClassification:
        """
        分类项目类型

        优先级：
        1. 显式配置（project_type已指定且合法）
        2. URL关键词推断
        3. 默认值 internal

        Args:
            project_type: 显式指定的项目类型
            base_url: 目标系统URL

        Returns:
            ProjectClassification 分类结果
        """
        # 1. 显式配置
        if project_type and project_type in URL_KEYWORD_MAP:
            return self._build_result(
                project_type=project_type,
                confidence=1.0,
                method="explicit",
                keywords=[],
            )

        # 2. URL关键词推断
        if base_url:
            inferred = self._infer_from_url(base_url)
            if inferred:
                return inferred

        # 3. 默认值
        return self._build_result(
            project_type="internal",
            confidence=0.5,
            method="default",
            keywords=[],
        )

    def _infer_from_url(self, base_url: str) -> Optional[ProjectClassification]:
        """从URL关键词推断项目类型"""
        url_lower = base_url.lower()
        best_match = None
        best_count = 0

        for ptype, keywords in URL_KEYWORD_MAP.items():
            matched = [kw for kw in keywords if kw in url_lower]
            if len(matched) > best_count:
                best_count = len(matched)
                best_match = (ptype, matched)

        if best_match:
            ptype, keywords = best_match
            confidence = min(0.6 + best_count * 0.15, 0.95)
            return self._build_result(
                project_type=ptype,
                confidence=confidence,
                method="url_keyword",
                keywords=keywords,
            )
        return None

    def _build_result(
        self,
        project_type: str,
        confidence: float,
        method: str,
        keywords: list,
    ) -> ProjectClassification:
        """构建分类结果"""
        from .config_parser import EvaluationWeights

        weights_preset = EvaluationWeights.PRESETS.get(
            project_type, EvaluationWeights.PRESETS["internal"]
        )

        return ProjectClassification(
            project_type=project_type,
            confidence=confidence,
            detection_method=method,
            matched_keywords=keywords,
            recommended_weights=weights_preset,
        )
