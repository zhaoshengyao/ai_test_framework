"""
S1.5 - 变更分析器
==================
版本号解析、API文档diff、回归风险评估
"""

from dataclasses import dataclass
from enum import Enum
from typing import Optional


class ChangeLevel(Enum):
    """变更级别"""
    MAJOR = "major"    # 大版本变更，全量测试
    MINOR = "minor"    # 小版本变更，变更+P0/P1
    PATCH = "patch"    # 补丁变更，变更+P0
    NONE = "none"      # 无版本变化


class RegressionRisk(Enum):
    """回归风险等级"""
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


@dataclass
class VersionInfo:
    """版本信息"""
    major: int = 0
    minor: int = 0
    patch: int = 0
    raw: str = ""

    def __str__(self):
        return f"{self.major}.{self.minor}.{self.patch}"


@dataclass
class ChangeAnalysisResult:
    """变更分析结果"""
    old_version: Optional[VersionInfo] = None
    new_version: Optional[VersionInfo] = None
    change_level: ChangeLevel = ChangeLevel.NONE
    regression_risk: RegressionRisk = RegressionRisk.LOW
    changed_apis: list = None       # 变更的API列表
    changed_pages: list = None      # 变更的页面列表
    recommended_scope: str = ""     # 推荐测试范围
    risk_factors: list = None       # 风险因子

    def __post_init__(self):
        if self.changed_apis is None:
            self.changed_apis = []
        if self.changed_pages is None:
            self.changed_pages = []
        if self.risk_factors is None:
            self.risk_factors = []


class ChangeAnalyzer:
    """
    S1.5 变更分析器
    解析版本变更，评估回归风险，推荐测试范围
    """

    def analyze_version_change(self, old_version: str, new_version: str) -> ChangeAnalysisResult:
        """
        分析版本变更

        Args:
            old_version: 旧版本号 (e.g. "1.2.3")
            new_version: 新版本号 (e.g. "1.3.0")

        Returns:
            ChangeAnalysisResult 变更分析结果
        """
        old_v = self._parse_version(old_version)
        new_v = self._parse_version(new_version)

        result = ChangeAnalysisResult(old_version=old_v, new_version=new_v)

        # 判断变更级别
        if new_v.major > old_v.major:
            result.change_level = ChangeLevel.MAJOR
            result.regression_risk = RegressionRisk.HIGH
            result.recommended_scope = "全量测试：所有功能+接口+性能+安全"
        elif new_v.minor > old_v.minor:
            result.change_level = ChangeLevel.MINOR
            result.regression_risk = RegressionRisk.MEDIUM
            result.recommended_scope = "变更相关+P0/P1测试：功能+接口重点覆盖"
        elif new_v.patch > old_v.patch:
            result.change_level = ChangeLevel.PATCH
            result.regression_risk = RegressionRisk.LOW
            result.recommended_scope = "变更相关+P0测试：核心功能验证"
        else:
            result.change_level = ChangeLevel.NONE
            result.regression_risk = RegressionRisk.LOW
            result.recommended_scope = "无版本变化，按需测试"

        return result

    def analyze_api_diff(self, old_api_doc: dict, new_api_doc: dict) -> dict:
        """
        分析API文档差异

        Args:
            old_api_doc: 旧版API文档
            new_api_doc: 新版API文档

        Returns:
            差异分析结果
        """
        # TODO: 实现API文档diff
        # 1. 对比endpoints列表
        # 2. 识别新增/删除/修改的API
        # 3. 分析参数变化
        # 4. 评估影响范围
        return {
            "added_apis": [],
            "removed_apis": [],
            "modified_apis": [],
            "impact_assessment": "pending",
        }

    def assess_regression_risk(self, change_result: ChangeAnalysisResult) -> RegressionRisk:
        """
        综合评估回归风险

        考虑因素：
        - 版本变更级别
        - API变更数量和类型
        - 页面变更范围
        - 技术栈变更
        """
        risk_score = 0

        # 版本级别基础分
        level_scores = {
            ChangeLevel.MAJOR: 60,
            ChangeLevel.MINOR: 30,
            ChangeLevel.PATCH: 10,
            ChangeLevel.NONE: 0,
        }
        risk_score += level_scores.get(change_result.change_level, 0)

        # API变更影响
        risk_score += len(change_result.changed_apis) * 5

        # 页面变更影响
        risk_score += len(change_result.changed_pages) * 3

        # 风险因子加分
        for factor in change_result.risk_factors:
            risk_score += 10

        # 映射到风险等级
        if risk_score >= 60:
            return RegressionRisk.HIGH
        elif risk_score >= 30:
            return RegressionRisk.MEDIUM
        else:
            return RegressionRisk.LOW

    def _parse_version(self, version_str: str) -> VersionInfo:
        """解析版本号字符串"""
        try:
            parts = version_str.strip().split(".")
            return VersionInfo(
                major=int(parts[0]) if len(parts) > 0 else 0,
                minor=int(parts[1]) if len(parts) > 1 else 0,
                patch=int(parts[2]) if len(parts) > 2 else 0,
                raw=version_str,
            )
        except (ValueError, IndexError):
            return VersionInfo(raw=version_str)
