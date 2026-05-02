"""
S9.1 - 结果聚合器
==================
聚合S5-S8各域执行结果，支持：
- 各域详细数据规范化解析（适配S5-S8输出格式）
- 历史趋势对比（环比变化检测）
- 异常检测（环比突变告警）
- 执行耗时统计与效率评估
"""

from dataclasses import dataclass, field
from typing import Optional
import time


# ─────────────────── 数据结构 ───────────────────

@dataclass
class PriorityBreakdown:
    """优先级拆分（P0/P1/P2）"""
    p0_total: int = 0
    p0_passed: int = 0
    p0_failed: int = 0
    p0_pass_rate: float = 0.0
    p1_total: int = 0
    p1_passed: int = 0
    p1_failed: int = 0
    p1_pass_rate: float = 0.0
    p2_total: int = 0
    p2_passed: int = 0
    p2_failed: int = 0
    p2_pass_rate: float = 0.0


@dataclass
class DefectDensity:
    """缺陷密度"""
    total_defects: int = 0
    total_test_points: int = 0    # 测试点数（用例×断言数估算）
    density: float = 0.0          # 缺陷/测试点
    severity_breakdown: dict = field(default_factory=dict)  # {"critical": N, "high": N, ...}


@dataclass
class DomainResult:
    """单域执行结果"""
    domain: str           # functional / api / performance / security
    total: int = 0
    passed: int = 0
    failed: int = 0
    skipped: int = 0
    error: int = 0
    pass_rate: float = 0.0
    duration_ms: float = 0
    details: dict = field(default_factory=dict)
    priority_breakdown: Optional[PriorityBreakdown] = None
    defect_density: Optional[DefectDensity] = None


@dataclass
class TrendPoint:
    """趋势数据点"""
    build_id: str = ""
    timestamp: float = 0.0
    total: int = 0
    passed: int = 0
    failed: int = 0
    pass_rate: float = 0.0


@dataclass
class AnomalyAlert:
    """异常告警"""
    domain: str
    metric: str           # pass_rate / failed_count / duration
    current_value: float
    previous_value: float
    change_pct: float     # 变化百分比
    severity: str         # warning / critical
    message: str


@dataclass
class AggregatedResult:
    """聚合结果"""
    functional: Optional[DomainResult] = None
    api: Optional[DomainResult] = None
    performance: Optional[DomainResult] = None
    security: Optional[DomainResult] = None
    overall_total: int = 0
    overall_passed: int = 0
    overall_failed: int = 0
    overall_skipped: int = 0
    overall_error: int = 0
    overall_pass_rate: float = 0.0
    total_duration_ms: float = 0
    anomalies: list = field(default_factory=list)   # AnomalyAlert列表
    trends: list = field(default_factory=list)       # TrendPoint列表（历史趋势）
    build_id: str = ""
    timestamp: float = 0.0


# ─────────────────── 异常检测阈值 ───────────────────

ANOMALY_THRESHOLDS = {
    "pass_rate_drop_warning": 0.10,    # 通过率下降10%告警
    "pass_rate_drop_critical": 0.25,   # 通过率下降25%严重告警
    "failed_increase_warning": 0.30,   # 失败数增加30%告警
    "failed_increase_critical": 0.50,  # 失败数增加50%严重告警
    "duration_spike_warning": 0.50,    # 耗时增加50%告警
    "duration_spike_critical": 1.00,   # 耗时翻倍严重告警
}


# ─────────────────── 聚合器 ───────────────────

class ResultAggregator:
    """
    S9.1 结果聚合器
    从各域执行摘要聚合为统一结果，支持：
    - 各域S5-S8输出格式自动适配
    - 优先级拆分（P0/P1/P2）
    - 缺陷密度计算
    - 历史趋势对比
    - 环比异常检测
    """

    def __init__(self, thresholds: dict = None):
        self.thresholds = thresholds or ANOMALY_THRESHOLDS.copy()

    def aggregate(self, execution_summaries: dict,
                  previous_result: AggregatedResult = None,
                  build_id: str = "") -> AggregatedResult:
        """
        聚合各域执行结果

        Args:
            execution_summaries: 各域执行摘要
                {"functional": {...}, "api": {...}, "performance": {...}, "security": {...}}
            previous_result: 上一次聚合结果（用于趋势对比和异常检测）
            build_id: 构建ID

        Returns:
            AggregatedResult 聚合结果
        """
        result = AggregatedResult(
            build_id=build_id,
            timestamp=time.time(),
        )

        # 1. 逐域解析
        for domain in ["functional", "api", "performance", "security"]:
            summary = execution_summaries.get(domain, {})
            domain_result = self._parse_domain(domain, summary)
            setattr(result, domain, domain_result)

        # 2. 总体统计
        domains = [result.functional, result.api, result.performance, result.security]
        result.overall_total = sum(d.total for d in domains if d)
        result.overall_passed = sum(d.passed for d in domains if d)
        result.overall_failed = sum(d.failed for d in domains if d)
        result.overall_skipped = sum(d.skipped for d in domains if d)
        result.overall_error = sum(d.error for d in domains if d)
        result.overall_pass_rate = self._calc_pass_rate(result.overall_passed, result.overall_total)
        result.total_duration_ms = sum(d.duration_ms for d in domains if d)

        # 3. 异常检测
        if previous_result:
            result.anomalies = self._detect_anomalies(result, previous_result)
            result.trends = self._build_trend(result, previous_result)

        return result

    # ────────── 各域解析 ──────────

    def _parse_domain(self, domain: str, summary: dict) -> DomainResult:
        """解析单域执行摘要，适配S5-S8不同输出格式"""
        if not summary:
            return DomainResult(domain=domain)

        # 通用字段提取（兼容多种命名风格）
        total = summary.get("total", summary.get("total_cases", 0))
        passed = summary.get("passed", summary.get("pass", summary.get("success", 0)))
        failed = summary.get("failed", summary.get("fail", summary.get("failure", 0)))
        skipped = summary.get("skipped", summary.get("skip", 0))
        error = summary.get("error", summary.get("errors", 0))
        duration_ms = summary.get("duration_ms", summary.get("duration", summary.get("elapsed_ms", 0)))
        # 防御性处理：将 None 转为 0（mock 数据或 LLM 返回可能含 None）
        total = int(total) if total is not None else 0
        passed = int(passed) if passed is not None else 0
        failed = int(failed) if failed is not None else 0
        skipped = int(skipped) if skipped is not None else 0
        error = int(error) if error is not None else 0
        duration_ms = float(duration_ms) if duration_ms is not None else 0.0

        domain_result = DomainResult(
            domain=domain,
            total=total,
            passed=passed,
            failed=failed,
            skipped=skipped,
            error=error,
            pass_rate=self._calc_pass_rate(passed, total),
            duration_ms=duration_ms,
            details=summary,
        )

        # 优先级拆分
        priority_data = summary.get("priority_breakdown", summary.get("by_priority", None))
        if priority_data:
            domain_result.priority_breakdown = self._parse_priority(priority_data)
        elif any(k.startswith("p0") for k in summary):
            # 兼容平铺格式：p0_total, p0_passed 等
            domain_result.priority_breakdown = self._parse_priority_flat(summary)

        # 缺陷密度
        defect_data = summary.get("defect_density", summary.get("defects", None))
        if defect_data:
            domain_result.defect_density = self._parse_defect_density(defect_data)
        elif failed > 0:
            # 自动计算缺陷密度
            domain_result.defect_density = DefectDensity(
                total_defects=failed,
                total_test_points=total,
                density=round(failed / max(total, 1), 4),
            )

        return domain_result

    def _parse_priority(self, data: dict) -> PriorityBreakdown:
        """解析优先级拆分数据（嵌套格式）"""
        p0 = data.get("p0", data.get("P0", {}))
        p1 = data.get("p1", data.get("P1", {}))
        p2 = data.get("p2", data.get("P2", {}))

        return PriorityBreakdown(
            p0_total=p0.get("total", 0), p0_passed=p0.get("passed", 0), p0_failed=p0.get("failed", 0),
            p0_pass_rate=self._calc_pass_rate(p0.get("passed", 0), p0.get("total", 0)),
            p1_total=p1.get("total", 0), p1_passed=p1.get("passed", 0), p1_failed=p1.get("failed", 0),
            p1_pass_rate=self._calc_pass_rate(p1.get("passed", 0), p1.get("total", 0)),
            p2_total=p2.get("total", 0), p2_passed=p2.get("passed", 0), p2_failed=p2.get("failed", 0),
            p2_pass_rate=self._calc_pass_rate(p2.get("passed", 0), p2.get("total", 0)),
        )

    def _parse_priority_flat(self, data: dict) -> PriorityBreakdown:
        """解析优先级拆分数据（平铺格式 p0_total, p0_passed...）"""
        return PriorityBreakdown(
            p0_total=data.get("p0_total", 0), p0_passed=data.get("p0_passed", 0),
            p0_failed=data.get("p0_failed", 0),
            p0_pass_rate=self._calc_pass_rate(data.get("p0_passed", 0), data.get("p0_total", 0)),
            p1_total=data.get("p1_total", 0), p1_passed=data.get("p1_passed", 0),
            p1_failed=data.get("p1_failed", 0),
            p1_pass_rate=self._calc_pass_rate(data.get("p1_passed", 0), data.get("p1_total", 0)),
            p2_total=data.get("p2_total", 0), p2_passed=data.get("p2_passed", 0),
            p2_failed=data.get("p2_failed", 0),
            p2_pass_rate=self._calc_pass_rate(data.get("p2_passed", 0), data.get("p2_total", 0)),
        )

    def _parse_defect_density(self, data) -> DefectDensity:
        """解析缺陷密度"""
        if isinstance(data, dict):
            return DefectDensity(
                total_defects=data.get("total_defects", data.get("count", 0)),
                total_test_points=data.get("total_test_points", data.get("points", 0)),
                density=data.get("density", 0.0),
                severity_breakdown=data.get("severity_breakdown", data.get("by_severity", {})),
            )
        elif isinstance(data, (int, float)):
            return DefectDensity(total_defects=int(data))
        return DefectDensity()

    # ────────── 异常检测 ──────────

    def _detect_anomalies(self, current: AggregatedResult,
                          previous: AggregatedResult) -> list[AnomalyAlert]:
        """环比异常检测"""
        anomalies = []

        for domain in ["functional", "api", "performance", "security"]:
            cur = getattr(current, domain, None)
            prev = getattr(previous, domain, None)
            if not cur or not prev or prev.total == 0:
                continue

            # 通过率下降检测
            rate_drop = prev.pass_rate - cur.pass_rate
            if rate_drop >= self.thresholds["pass_rate_drop_critical"]:
                anomalies.append(AnomalyAlert(
                    domain=domain, metric="pass_rate",
                    current_value=cur.pass_rate, previous_value=prev.pass_rate,
                    change_pct=round(rate_drop, 4), severity="critical",
                    message=f"{domain}通过率从{prev.pass_rate:.1%}降至{cur.pass_rate:.1%}，下降{rate_drop:.1%}",
                ))
            elif rate_drop >= self.thresholds["pass_rate_drop_warning"]:
                anomalies.append(AnomalyAlert(
                    domain=domain, metric="pass_rate",
                    current_value=cur.pass_rate, previous_value=prev.pass_rate,
                    change_pct=round(rate_drop, 4), severity="warning",
                    message=f"{domain}通过率从{prev.pass_rate:.1%}降至{cur.pass_rate:.1%}，下降{rate_drop:.1%}",
                ))

            # 失败数增加检测
            if prev.failed > 0:
                failed_increase = (cur.failed - prev.failed) / prev.failed
                if failed_increase >= self.thresholds["failed_increase_critical"]:
                    anomalies.append(AnomalyAlert(
                        domain=domain, metric="failed_count",
                        current_value=cur.failed, previous_value=prev.failed,
                        change_pct=round(failed_increase, 4), severity="critical",
                        message=f"{domain}失败数从{prev.failed}增至{cur.failed}，增加{failed_increase:.0%}",
                    ))
                elif failed_increase >= self.thresholds["failed_increase_warning"]:
                    anomalies.append(AnomalyAlert(
                        domain=domain, metric="failed_count",
                        current_value=cur.failed, previous_value=prev.failed,
                        change_pct=round(failed_increase, 4), severity="warning",
                        message=f"{domain}失败数从{prev.failed}增至{cur.failed}，增加{failed_increase:.0%}",
                    ))
            elif cur.failed > 0 and prev.failed == 0:
                # 从0到N，直接严重告警
                anomalies.append(AnomalyAlert(
                    domain=domain, metric="failed_count",
                    current_value=cur.failed, previous_value=0,
                    change_pct=1.0, severity="critical",
                    message=f"{domain}从0失败变为{cur.failed}失败",
                ))

            # 耗时突增检测
            if prev.duration_ms > 0:
                duration_increase = (cur.duration_ms - prev.duration_ms) / prev.duration_ms
                if duration_increase >= self.thresholds["duration_spike_critical"]:
                    anomalies.append(AnomalyAlert(
                        domain=domain, metric="duration",
                        current_value=cur.duration_ms, previous_value=prev.duration_ms,
                        change_pct=round(duration_increase, 4), severity="critical",
                        message=f"{domain}耗时从{prev.duration_ms:.0f}ms增至{cur.duration_ms:.0f}ms，增加{duration_increase:.0%}",
                    ))
                elif duration_increase >= self.thresholds["duration_spike_warning"]:
                    anomalies.append(AnomalyAlert(
                        domain=domain, metric="duration",
                        current_value=cur.duration_ms, previous_value=prev.duration_ms,
                        change_pct=round(duration_increase, 4), severity="warning",
                        message=f"{domain}耗时从{prev.duration_ms:.0f}ms增至{cur.duration_ms:.0f}ms，增加{duration_increase:.0%}",
                    ))

        return anomalies

    def _build_trend(self, current: AggregatedResult,
                     previous: AggregatedResult) -> list[TrendPoint]:
        """构建趋势数据"""
        trends = []

        # 添加历史数据点
        trends.append(TrendPoint(
            build_id=previous.build_id,
            timestamp=previous.timestamp,
            total=previous.overall_total,
            passed=previous.overall_passed,
            failed=previous.overall_failed,
            pass_rate=previous.overall_pass_rate,
        ))

        # 添加当前数据点
        trends.append(TrendPoint(
            build_id=current.build_id,
            timestamp=current.timestamp,
            total=current.overall_total,
            passed=current.overall_passed,
            failed=current.overall_failed,
            pass_rate=current.overall_pass_rate,
        ))

        return trends

    # ────────── 工具方法 ──────────

    def _calc_pass_rate(self, passed: int, total: int) -> float:
        """计算通过率"""
        return round(passed / max(total, 1), 4)
