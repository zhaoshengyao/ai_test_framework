"""
S7.3 - CV稳态检测器
====================
变异系数(CV)检测性能指标是否进入稳态

增强功能：
- scipy 统计检验（正态性 + 平稳性辅助判断）
- 滑动窗口 CV + 趋势检测双因子稳态判定
- 预热期自动识别（而非固定比例切割）
- 稳态可信度量化评估
- 异常值过滤（IQR法）避免噪声干扰
"""

from dataclasses import dataclass, field
from typing import Optional
import math

try:
    from scipy import stats as scipy_stats
    HAS_SCIPY = True
except ImportError:
    HAS_SCIPY = False


# ─── 数据结构 ──────────────────────────────────────────────

@dataclass
class StabilityResult:
    """稳态检测结果"""
    is_stable: bool = False
    cv_value: float = 0.0          # 整体变异系数
    cv_threshold: float = 0.05     # CV阈值
    warmup_samples: int = 0        # 预热期样本数
    stable_samples: int = 0        # 稳态期样本数
    mean: float = 0.0
    std_dev: float = 0.0
    confidence: float = 0.0        # 可信度 0~1
    # 增强字段
    steady_start_index: int = 0    # 稳态起始索引
    trend_slope: float = 0.0       # 趋势斜率（越小越稳定）
    trend_p_value: float = 1.0     # 趋势检验 p 值
    outlier_count: int = 0         # 过滤的异常值数量
    is_normal: bool = False        # 正态性检验结果
    normality_p: float = 1.0       # 正态性 p 值
    window_cv_details: list = field(default_factory=list)  # 滑动窗口CV明细


# ─── CV 稳态检测器 ─────────────────────────────────────────

class CVStabilityDetector:
    """
    S7.3 CV稳态检测器

    专利点：预热稳态可信度评估
    双因子稳态判定：
    1. 滑动窗口 CV < 阈值 → 局部波动可控
    2. 线性趋势斜率不显著 → 无系统性漂移
    两者同时满足才判定为稳态，提高结果可靠性
    """

    def __init__(
        self,
        cv_threshold: float = 0.05,
        window_size: int = 10,
        min_samples: int = 30,
        trend_alpha: float = 0.05,
        outlier_method: str = "iqr",
        outlier_threshold: float = 1.5,
    ):
        """
        Args:
            cv_threshold: CV阈值，默认5%
            window_size: 滑动窗口大小
            min_samples: 最小样本数
            trend_alpha: 趋势检验显著性水平
            outlier_method: 异常值过滤方法 (iqr / none)
            outlier_threshold: IQR倍数阈值（默认1.5）
        """
        self.cv_threshold = cv_threshold
        self.window_size = window_size
        self.min_samples = min_samples
        self.trend_alpha = trend_alpha
        self.outlier_method = outlier_method
        self.outlier_threshold = outlier_threshold

    def detect(self, samples: list[float], warmup_ratio: float = 0.0) -> StabilityResult:
        """
        检测数据是否进入稳态

        Args:
            samples: 响应时间样本列表(ms)
            warmup_ratio: 预热期比例（0 = 自动检测）

        Returns:
            StabilityResult 稳态检测结果
        """
        result = StabilityResult(cv_threshold=self.cv_threshold)

        if len(samples) < self.min_samples:
            result.warmup_samples = len(samples)
            result.confidence = 0.0
            return result

        # 1. 异常值过滤
        filtered, outlier_count = self._filter_outliers(samples)
        result.outlier_count = outlier_count

        # 2. 预热/稳态切分
        if warmup_ratio > 0:
            # 固定比例切分
            warmup_count = int(len(filtered) * warmup_ratio)
        else:
            # 自动检测稳态起点
            warmup_count = self._detect_steady_start(filtered)

        result.warmup_samples = warmup_count
        result.steady_start_index = warmup_count
        stable_data = filtered[warmup_count:]
        result.stable_samples = len(stable_data)

        if len(stable_data) < self.window_size:
            result.confidence = 0.0
            return result

        # 3. 整体统计
        mean = sum(stable_data) / len(stable_data)
        std_dev = self._calculate_std(stable_data)
        overall_cv = std_dev / mean if mean > 0 else float("inf")

        result.mean = round(mean, 2)
        result.std_dev = round(std_dev, 2)
        result.cv_value = round(overall_cv, 4)

        # 4. 滑动窗口 CV 分析
        window_details = self._sliding_window_cv(stable_data)
        result.window_cv_details = window_details

        # 5. 趋势检测
        trend_slope, trend_p = self._detect_trend(stable_data)
        result.trend_slope = round(trend_slope, 6)
        result.trend_p_value = round(trend_p, 4)

        # 6. 正态性检验（scipy）
        if HAS_SCIPY and len(stable_data) >= 20:
            try:
                _, normality_p = scipy_stats.normaltest(stable_data)
                result.is_normal = normality_p > 0.05
                result.normality_p = round(normality_p, 4)
            except Exception:
                pass

        # 7. 双因子稳态判定
        cv_stable = overall_cv < self.cv_threshold
        trend_stable = trend_p > self.trend_alpha  # 无显著趋势
        result.is_stable = cv_stable and trend_stable

        # 8. 可信度计算
        result.confidence = self._calculate_confidence(
            overall_cv, trend_p, len(stable_data), window_details
        )

        return result

    # ─── 内部方法 ───────────────────────────────────────

    def _filter_outliers(self, data: list[float]) -> tuple[list[float], int]:
        """IQR 异常值过滤"""
        if self.outlier_method != "iqr" or len(data) < 4:
            return data[:], 0

        sorted_data = sorted(data)
        n = len(sorted_data)
        q1 = sorted_data[n // 4]
        q3 = sorted_data[3 * n // 4]
        iqr = q3 - q1
        lower = q1 - self.outlier_threshold * iqr
        upper = q3 + self.outlier_threshold * iqr

        filtered = [x for x in data if lower <= x <= upper]
        return filtered, len(data) - len(filtered)

    def _detect_steady_start(self, data: list[float]) -> int:
        """
        自动检测稳态起始索引

        策略：连续 window_size 个滑动窗口的 CV 均 < 阈值
        """
        n = len(data)
        consecutive_stable = 0

        for i in range(n - self.window_size + 1):
            window = data[i:i + self.window_size]
            cv = self._calculate_cv(window)

            if cv < self.cv_threshold:
                consecutive_stable += 1
                if consecutive_stable >= self.window_size:
                    # 回溯到第一个稳定窗口
                    return max(0, i - self.window_size + 1)
            else:
                consecutive_stable = 0

        return 0  # 未检测到明确稳态，从头开始

    def _sliding_window_cv(self, data: list[float]) -> list[dict]:
        """滑动窗口 CV 明细"""
        details = []
        n = len(data)
        for i in range(n - self.window_size + 1):
            window = data[i:i + self.window_size]
            cv = self._calculate_cv(window)
            details.append({
                "window_start": i,
                "cv": round(cv, 6),
                "is_stable": cv < self.cv_threshold,
            })
        return details

    def _detect_trend(self, data: list[float]) -> tuple[float, float]:
        """
        线性趋势检测

        Returns:
            (slope, p_value)  斜率越小、p值越大 → 越稳定
        """
        n = len(data)
        if n < 3:
            return 0.0, 1.0

        # 简单线性回归
        x = list(range(n))
        x_mean = sum(x) / n
        y_mean = sum(data) / n

        ss_xy = sum((x[i] - x_mean) * (data[i] - y_mean) for i in range(n))
        ss_xx = sum((xi - x_mean) ** 2 for xi in x)

        if ss_xx == 0:
            return 0.0, 1.0

        slope = ss_xy / ss_xx

        # 显著性检验
        if HAS_SCIPY and n >= 3:
            try:
                _, p_value = scipy_stats.pearsonr(x, data)
                return slope, p_value
            except Exception:
                pass

        # 回退：手工计算
        # 用 slope 的标准误差近似判断
        y_pred = [slope * xi + (y_mean - slope * x_mean) for xi in x]
        residuals = [data[i] - y_pred[i] for i in range(n)]
        se = (sum(r ** 2 for r in residuals) / (n - 2)) ** 0.5 if n > 2 else 0
        slope_se = se / (ss_xx ** 0.5) if ss_xx > 0 and se > 0 else 1.0

        # t 检验
        t_stat = abs(slope) / slope_se if slope_se > 0 else 0
        # 近似 p 值（t > 2 大致对应 p < 0.05）
        p_value = max(0.0, 1.0 - t_stat / 3.0) if t_stat < 3 else 0.01

        return slope, p_value

    def _calculate_cv(self, data: list[float]) -> float:
        """计算变异系数"""
        if len(data) < 2:
            return float("inf")
        mean = sum(data) / len(data)
        if mean == 0:
            return float("inf")
        std = self._calculate_std(data)
        return std / abs(mean)

    @staticmethod
    def _calculate_std(data: list[float]) -> float:
        """计算标准差（样本，n-1）"""
        if len(data) < 2:
            return 0.0
        mean = sum(data) / len(data)
        variance = sum((x - mean) ** 2 for x in data) / (len(data) - 1)
        return math.sqrt(variance)

    def _calculate_confidence(
        self,
        cv: float,
        trend_p: float,
        sample_count: int,
        window_details: list[dict],
    ) -> float:
        """
        综合可信度评分

        权重：CV(40%) + 趋势(30%) + 样本量(20%) + 窗口稳定率(10%)
        """
        # CV 因子：cv 越小越可信
        cv_factor = max(0, 1.0 - cv / self.cv_threshold) if cv < self.cv_threshold * 2 else 0.0

        # 趋势因子：p 值越大越可信
        trend_factor = min(trend_p / self.trend_alpha, 1.0) if self.trend_alpha > 0 else 1.0

        # 样本量因子
        sample_factor = min(sample_count / 100, 1.0)

        # 窗口稳定率
        if window_details:
            stable_windows = sum(1 for w in window_details if w["is_stable"])
            window_factor = stable_windows / len(window_details)
        else:
            window_factor = 0.0

        confidence = (
            cv_factor * 0.4
            + trend_factor * 0.3
            + sample_factor * 0.2
            + window_factor * 0.1
        )

        return round(min(confidence, 1.0), 4)
