"""
S7.4 - 偏相关瓶颈分析器
========================
偏相关分析定位性能瓶颈指标

核心算法：
- 基于 scipy 的偏相关系数计算（矩阵求逆法）
- 控制其他变量后，精准识别与响应时间真正相关的指标
- 排除虚假相关（如 CPU 和内存同时受负载影响而呈现相关）

专利点：指标关联瓶颈定位
在多指标共线性环境下，通过偏相关分析剥离间接影响，
识别真正导致性能瓶颈的根因指标，而非表面相关的代理指标
"""

from dataclasses import dataclass, field
from typing import Optional
import math

try:
    import numpy as np
    HAS_NUMPY = True
except ImportError:
    HAS_NUMPY = False


# ─── 数据结构 ──────────────────────────────────────────────

@dataclass
class BottleneckIndicator:
    """瓶颈指标"""
    metric_name: str
    correlation: float          # 偏相关系数
    is_bottleneck: bool = False
    impact_level: str = "low"   # low / medium / high / critical
    description: str = ""
    # 增强字段
    raw_correlation: float = 0.0   # 原始 Pearson 相关系数
    partial_vs_raw_diff: float = 0.0  # 偏相关 vs 原始相关差值（排除虚假相关）
    confidence_interval: tuple = (0.0, 0.0)  # 95% 置信区间


@dataclass
class PartialCorrResult:
    """偏相关分析结果"""
    target_metric: str          # 目标指标(如响应时间)
    bottlenecks: list = field(default_factory=list)  # BottleneckIndicator列表
    credibility_scores: dict = field(default_factory=dict)
    raw_correlations: dict = field(default_factory=dict)    # 原始相关系数
    # 增强字段
    correlation_matrix: dict = field(default_factory=dict)  # 完整偏相关矩阵
    variance_inflation: dict = field(default_factory=dict)  # 方差膨胀因子（VIF）
    method: str = "matrix_inverse"  # 计算方法
    sample_size: int = 0
    warnings: list = field(default_factory=list)


# ─── 偏相关瓶颈分析器 ──────────────────────────────────────

class PartialCorrelationAnalyzer:
    """
    S7.4 偏相关瓶颈分析器

    矩阵求逆法计算偏相关系数：
    1. 构建所有指标的 Pearson 相关矩阵 R
    2. 对 R 求逆得 R⁻¹
    3. 偏相关系数 r_ij = -R⁻¹[i,j] / sqrt(R⁻¹[i,i] * R⁻¹[j,j])

    优势：一次性计算所有变量对之间的偏相关，无需逐阶消元
    """

    def __init__(self, bottleneck_threshold: float = 0.6):
        """
        Args:
            bottleneck_threshold: 瓶颈判定阈值(偏相关系数绝对值)
        """
        self.bottleneck_threshold = bottleneck_threshold

    def analyze(self, metrics_data: dict, target: str = "response_time") -> PartialCorrResult:
        """
        执行偏相关分析

        Args:
            metrics_data: 指标数据 {"cpu": [...], "memory": [...], "response_time": [...], ...}
            target: 目标指标名称

        Returns:
            PartialCorrResult 分析结果
        """
        result = PartialCorrResult(target_metric=target)

        if target not in metrics_data:
            result.warnings.append(f"目标指标 '{target}' 不存在于数据中")
            return result

        # 提取有效指标（等长且非空）
        valid_metrics = self._validate_metrics(metrics_data)
        if len(valid_metrics) < 2:
            result.warnings.append("有效指标不足2个，无法进行偏相关分析")
            return result

        metric_names = list(valid_metrics.keys())
        n_samples = len(next(iter(valid_metrics.values())))
        result.sample_size = n_samples

        # 1. 计算 Pearson 相关矩阵
        corr_matrix = self._pearson_correlation_matrix(valid_metrics, metric_names)

        # 2. 计算偏相关矩阵（矩阵求逆法）
        partial_matrix, method = self._partial_correlation_matrix(corr_matrix, metric_names)
        result.method = method

        # 3. 存储 Pearson 原始相关
        target_idx = metric_names.index(target)
        for i, name in enumerate(metric_names):
            if name != target:
                result.raw_correlations[name] = round(corr_matrix[target_idx][i], 4)

        # 4. 提取目标指标的偏相关并构建瓶颈列表
        for i, name in enumerate(metric_names):
            if name == target:
                continue

            partial_corr = partial_matrix[target_idx][i]
            raw_corr = corr_matrix[target_idx][i]
            diff = abs(partial_corr) - abs(raw_corr)

            is_bottleneck = abs(partial_corr) >= self.bottleneck_threshold
            impact = self._classify_impact(abs(partial_corr))

            # 95% 置信区间（Fisher Z 变换近似）
            ci = self._confidence_interval(partial_corr, n_samples)

            result.bottlenecks.append(BottleneckIndicator(
                metric_name=name,
                correlation=round(partial_corr, 4),
                is_bottleneck=is_bottleneck,
                impact_level=impact,
                description=self._generate_description(name, target, partial_corr, raw_corr),
                raw_correlation=round(raw_corr, 4),
                partial_vs_raw_diff=round(diff, 4),
                confidence_interval=(round(ci[0], 4), round(ci[1], 4)),
            ))

        # 5. 按偏相关绝对值排序
        result.bottlenecks.sort(key=lambda x: abs(x.correlation), reverse=True)

        # 6. 计算可信度
        result.credibility_scores = self._calculate_credibility(valid_metrics, target)

        # 7. VIF 多重共线性检测
        result.variance_inflation = self._calculate_vif(corr_matrix, metric_names)

        # 8. 完整偏相关矩阵（可选，用于高级分析）
        result.correlation_matrix = {
            "pearson": {metric_names[i]: {metric_names[j]: round(corr_matrix[i][j], 4)
                                          for j in range(len(metric_names))}
                        for i in range(len(metric_names))},
            "partial": {metric_names[i]: {metric_names[j]: round(partial_matrix[i][j], 4)
                                          for j in range(len(metric_names))}
                        for i in range(len(metric_names))},
        }

        return result

    # ─── 核心算法 ───────────────────────────────────────

    def _partial_correlation_matrix(
        self, corr_matrix: list[list[float]], names: list[str]
    ) -> tuple[list[list[float]], str]:
        """
        矩阵求逆法计算偏相关矩阵

        r_ij|others = -P[i,j] / sqrt(P[i,i] * P[j,j])
        其中 P = R⁻¹

        Returns:
            (partial_corr_matrix, method_name)
        """
        n = len(names)
        if n < 2:
            return corr_matrix, "insufficient_data"

        # 尝试 numpy 路径
        if HAS_NUMPY:
            try:
                R = np.array(corr_matrix, dtype=np.float64)

                # 正则化：确保矩阵可逆（小对角扰动）
                R_reg = R + np.eye(n) * 1e-10

                # 求逆
                P = np.linalg.inv(R_reg)

                # 偏相关系数
                partial = np.zeros((n, n))
                for i in range(n):
                    for j in range(n):
                        if i == j:
                            partial[i][j] = 1.0
                        else:
                            denom = np.sqrt(P[i][i] * P[j][j])
                            partial[i][j] = -P[i][j] / denom if denom > 0 else 0.0

                # 裁剪到 [-1, 1]
                partial = np.clip(partial, -1.0, 1.0)

                return partial.tolist(), "matrix_inverse_numpy"

            except np.linalg.LinAlgError:
                pass  # 矩阵奇异，降级到手写方法
            except Exception:
                pass

        # 降级：手写高斯消元求逆
        try:
            P = self._gauss_inverse(corr_matrix)
            partial = [[0.0] * n for _ in range(n)]
            for i in range(n):
                for j in range(n):
                    if i == j:
                        partial[i][j] = 1.0
                    else:
                        denom = math.sqrt(abs(P[i][i] * P[j][j]))
                        partial[i][j] = -P[i][j] / denom if denom > 1e-15 else 0.0
                        # 裁剪
                        partial[i][j] = max(-1.0, min(1.0, partial[i][j]))
            return partial, "matrix_inverse_gauss"
        except Exception:
            # 最终降级：用逐对 Pearson 近似
            result_warnings = []
            partial = [[0.0] * n for _ in range(n)]
            for i in range(n):
                for j in range(n):
                    partial[i][j] = corr_matrix[i][j] if i != j else 1.0
            return partial, "pearson_approximation"

    @staticmethod
    def _gauss_inverse(matrix: list[list[float]]) -> list[list[float]]:
        """
        高斯消元法求逆矩阵

        适用于没有 numpy 时的降级路径
        """
        n = len(matrix)
        # 增广矩阵 [A | I]
        aug = [[0.0] * (2 * n) for _ in range(n)]
        for i in range(n):
            for j in range(n):
                aug[i][j] = matrix[i][j]
            aug[i][n + i] = 1.0

        # 正向消元
        for col in range(n):
            # 部分主元选取
            max_row = col
            for row in range(col + 1, n):
                if abs(aug[row][col]) > abs(aug[max_row][col]):
                    max_row = row
            aug[col], aug[max_row] = aug[max_row], aug[col]

            if abs(aug[col][col]) < 1e-15:
                # 奇异矩阵，添加小扰动
                aug[col][col] = 1e-10

            pivot = aug[col][col]
            for row in range(col, 2 * n):
                aug[col][row] /= pivot

            for row in range(n):
                if row == col:
                    continue
                factor = aug[row][col]
                for j in range(col, 2 * n):
                    aug[row][j] -= factor * aug[col][j]

        # 提取逆矩阵
        inv = [[aug[i][n + j] for j in range(n)] for i in range(n)]
        return inv

    # ─── Pearson 相关矩阵 ────────────────────────────────

    def _pearson_correlation_matrix(
        self, metrics: dict[str, list[float]], names: list[str]
    ) -> list[list[float]]:
        """计算完整 Pearson 相关矩阵"""
        n = len(names)
        matrix = [[0.0] * n for _ in range(n)]

        for i in range(n):
            for j in range(n):
                if i == j:
                    matrix[i][j] = 1.0
                elif j > i:
                    corr = self._pearson_correlation(metrics[names[i]], metrics[names[j]])
                    matrix[i][j] = corr
                    matrix[j][i] = corr

        return matrix

    @staticmethod
    def _pearson_correlation(x: list[float], y: list[float]) -> float:
        """计算 Pearson 相关系数"""
        n = min(len(x), len(y))
        if n < 2:
            return 0.0

        mean_x = sum(x[:n]) / n
        mean_y = sum(y[:n]) / n

        cov = sum((x[i] - mean_x) * (y[i] - mean_y) for i in range(n)) / n
        std_x = math.sqrt(sum((xi - mean_x) ** 2 for xi in x[:n]) / n)
        std_y = math.sqrt(sum((yi - mean_y) ** 2 for yi in y[:n]) / n)

        if std_x == 0 or std_y == 0:
            return 0.0

        return cov / (std_x * std_y)

    # ─── 辅助方法 ───────────────────────────────────────

    @staticmethod
    def _validate_metrics(metrics_data: dict) -> dict[str, list[float]]:
        """验证并过滤有效指标"""
        valid = {}
        for name, values in metrics_data.items():
            if not values or not isinstance(values, list):
                continue
            # 过滤 NaN / Inf
            clean = [float(v) for v in values if math.isfinite(v)]
            if len(clean) >= 3:
                valid[name] = clean

        # 确保所有指标等长
        if valid:
            min_len = min(len(v) for v in valid.values())
            valid = {k: v[:min_len] for k, v in valid.items()}

        return valid

    @staticmethod
    def _classify_impact(corr_abs: float) -> str:
        """分类影响级别"""
        if corr_abs >= 0.8:
            return "critical"
        elif corr_abs >= 0.6:
            return "high"
        elif corr_abs >= 0.4:
            return "medium"
        return "low"

    @staticmethod
    def _confidence_interval(r: float, n: int, alpha: float = 0.05) -> tuple[float, float]:
        """
        Fisher Z 变换计算偏相关系数的 95% 置信区间
        """
        if n < 4 or abs(r) >= 1.0:
            return (r, r)

        # Fisher Z 变换
        z = 0.5 * math.log((1 + r) / (1 - r))
        se = 1.0 / math.sqrt(n - 3)

        # 95% CI (Z ≈ 1.96)
        z_lo = z - 1.96 * se
        z_hi = z + 1.96 * se

        # 反变换
        r_lo = (math.exp(2 * z_lo) - 1) / (math.exp(2 * z_lo) + 1)
        r_hi = (math.exp(2 * z_hi) - 1) / (math.exp(2 * z_hi) + 1)

        return (r_lo, r_hi)

    @staticmethod
    def _generate_description(metric: str, target: str, partial_corr: float, raw_corr: float) -> str:
        """生成瓶颈描述"""
        direction = "正相关" if partial_corr > 0 else "负相关"
        strength = "强" if abs(partial_corr) >= 0.6 else "中等" if abs(partial_corr) >= 0.4 else "弱"

        # 检测虚假相关
        if abs(partial_corr) < 0.3 and abs(raw_corr) > 0.5:
            return (f"{metric}与{target}的原始相关较强({raw_corr:.2f})，"
                    f"但偏相关仅为{partial_corr:.2f}，可能存在虚假相关（受第三方变量影响）")

        return f"{metric}与{target}呈{strength}{direction}(偏相关={partial_corr:.4f})"

    @staticmethod
    def _calculate_credibility(data: dict, target: str) -> dict:
        """计算可信度评分"""
        n = len(data.get(target, []))
        credibility = min(n / 100, 1.0)
        return {
            "sample_size": n,
            "credibility": round(credibility, 2),
            "level": "high" if credibility >= 0.8 else "medium" if credibility >= 0.5 else "low",
        }

    def _calculate_vif(
        self, corr_matrix: list[list[float]], names: list[str]
    ) -> dict[str, float]:
        """
        方差膨胀因子（VIF）检测多重共线性

        VIF_i = 1 / (1 - R²_i)
        R²_i = 第 i 个指标对其他所有指标回归的 R²

        简化计算：VIF_i ≈ 1 / (1 - r_i_avg²)
        """
        n = len(names)
        vif = {}
        for i in range(n):
            # 使用其他指标对该指标的平均相关系数近似 R²
            other_corrs = [corr_matrix[i][j] ** 2 for j in range(n) if j != i]
            if other_corrs:
                r_sq_approx = sum(other_corrs) / len(other_corrs)
                if r_sq_approx < 1.0:
                    vif[names[i]] = round(1.0 / (1.0 - r_sq_approx), 2)
                else:
                    vif[names[i]] = float("inf")
            else:
                vif[names[i]] = 1.0

        return vif
