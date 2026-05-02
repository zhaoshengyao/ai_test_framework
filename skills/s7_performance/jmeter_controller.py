"""
S7.2 - JMeter控制器
====================
调用JMeter执行性能测试，收集结果

增强功能：
- JTL 结果解析（XML/CSV 两种格式）
- 性能指标聚合（百分位/吞吐量/错误率/标准差）
- 预热/稳态自动切分（结合 CV 稳态检测器）
- 多线程组结果分组统计
- 渐进压测支持（阶梯线程组）
"""

from dataclasses import dataclass, field
from typing import Optional
from pathlib import Path
from xml.etree.ElementTree import parse as xml_parse, Element
import csv
import io
import json
import logging
import subprocess
import time

logger = logging.getLogger(__name__)


# ─── 数据结构 ──────────────────────────────────────────────

@dataclass
class SampleResult:
    """单条采样结果"""
    timestamp: int = 0           # 毫秒时间戳
    elapsed: int = 0             # 响应时间(ms)
    label: str = ""              # 采样器名称
    response_code: str = ""      # HTTP状态码
    success: bool = True
    bytes_: int = 0              # 响应字节数
    latency: int = 0             # 延迟(ms)
    connect_time: int = 0        # 连接时间(ms)
    thread_name: str = ""        # 线程名
    error_message: str = ""


@dataclass
class MetricAggregation:
    """指标聚合结果"""
    label: str = ""              # 采样器/事务名称
    sample_count: int = 0
    error_count: int = 0
    error_rate: float = 0.0      # 0~1
    mean_ms: float = 0.0
    min_ms: int = 0
    max_ms: int = 0
    median_ms: float = 0.0
    p90_ms: float = 0.0
    p95_ms: float = 0.0
    p99_ms: float = 0.0
    std_dev_ms: float = 0.0
    throughput_tps: float = 0.0  # 每秒事务数
    avg_bytes: float = 0.0
    avg_latency_ms: float = 0.0
    avg_connect_ms: float = 0.0
    duration_sec: float = 0.0    # 统计时间窗口长度


@dataclass
class PhaseResult:
    """阶段结果（预热/稳态）"""
    phase_name: str = ""         # warmup / steady
    start_index: int = 0
    end_index: int = 0
    sample_count: int = 0
    metrics: dict[str, MetricAggregation] = field(default_factory=dict)


@dataclass
class JMeterResult:
    """JMeter执行结果"""
    exit_code: int = -1
    jtl_path: str = ""
    log_path: str = ""
    error_message: str = ""
    raw_output: str = ""
    # 解析后的结构化结果
    samples: list[SampleResult] = field(default_factory=list)
    metrics: dict[str, MetricAggregation] = field(default_factory=dict)  # label -> 聚合
    phases: list[PhaseResult] = field(default_factory=list)              # 预热/稳态切分
    total_duration_sec: float = 0.0


# ─── JTL 解析器 ────────────────────────────────────────────

class JTLParser:
    """
    JTL 文件解析器
    支持 XML 和 CSV 两种格式
    """

    @staticmethod
    def parse(jtl_path: str) -> list[SampleResult]:
        """自动识别格式并解析"""
        path = Path(jtl_path)
        if not path.exists():
            return []

        content = path.read_text(encoding="utf-8", errors="replace").strip()
        if not content:
            return []

        # XML 格式：以 < 开头
        if content.startswith("<"):
            return JTLParser._parse_xml(jtl_path)
        # CSV 格式
        return JTLParser._parse_csv(jtl_path)

    @staticmethod
    def _parse_xml(jtl_path: str) -> list[SampleResult]:
        """解析 XML 格式 JTL"""
        samples = []
        try:
            tree = xml_parse(jtl_path)
            root = tree.getroot()
            # 先收集所有 httpSample（HTTP 专用标签）
            http_sample_elems: set[Element] = set()
            for elem in root.iter("httpSample"):
                samples.append(JTLParser._xml_elem_to_sample(elem))
                http_sample_elems.add(elem)
            # 兼容 <sample> 标签，但排除已被 httpSample 收集的元素
            for elem in root.iter("sample"):
                if elem not in http_sample_elems:
                    samples.append(JTLParser._xml_elem_to_sample(elem))
        except Exception as e:
            logger.warning("JTL XML 解析失败: %s — %s", jtl_path, e)
        return samples

    @staticmethod
    def _xml_elem_to_sample(elem: Element) -> SampleResult:
        """XML 元素转 SampleResult"""
        success_str = elem.get("s", "true")
        return SampleResult(
            timestamp=int(elem.get("ts", "0")),
            elapsed=int(elem.get("t", "0")),
            label=elem.get("lb", ""),
            response_code=elem.get("rc", ""),
            success=success_str.lower() == "true",
            bytes_=int(elem.get("by", "0")),
            latency=int(elem.get("lt", "0")),
            connect_time=int(elem.get("ct", "0")),
            thread_name=elem.get("tn", ""),
        )

    @staticmethod
    def _parse_csv(jtl_path: str) -> list[SampleResult]:
        """解析 CSV 格式 JTL"""
        samples = []
        try:
            with open(jtl_path, "r", encoding="utf-8", errors="replace") as f:
                reader = csv.DictReader(f)
                for row in reader:
                    success_str = str(row.get("success", "true")).strip().lower()
                    samples.append(SampleResult(
                        timestamp=int(row.get("timeStamp", row.get("timestamp", "0"))),
                        elapsed=int(row.get("elapsed", row.get("time", "0"))),
                        label=row.get("label", ""),
                        response_code=str(row.get("responseCode", row.get("responseCode", ""))),
                        success=success_str == "true",
                        bytes_=int(row.get("bytes", "0")),
                        latency=int(row.get("Latency", row.get("latency", "0"))),
                        connect_time=int(row.get("Connect", row.get("connectTime", "0"))),
                        thread_name=row.get("threadName", ""),
                    ))
        except Exception as e:
            logger.warning("JTL CSV 解析失败: %s — %s", jtl_path, e)
        return samples


# ─── 指标聚合器 ────────────────────────────────────────────

class MetricsAggregator:
    """
    性能指标聚合器
    从采样结果计算百分位/吞吐量/错误率等
    """

    @staticmethod
    def aggregate(samples: list[SampleResult], label: str = "") -> MetricAggregation:
        """聚合单个 label 的指标"""
        if not samples:
            return MetricAggregation(label=label)

        response_times = [s.elapsed for s in samples]
        latencies = [s.latency for s in samples if s.latency > 0]
        connect_times = [s.connect_time for s in samples if s.connect_time > 0]
        byte_sizes = [s.bytes_ for s in samples if s.bytes_ > 0]
        error_count = sum(1 for s in samples if not s.success)

        # 排序用于百分位计算
        sorted_rt = sorted(response_times)
        n = len(sorted_rt)

        # 时间窗口
        timestamps = [s.timestamp for s in samples]
        duration_ms = max(timestamps) - min(timestamps) if n > 1 else 0
        duration_sec = duration_ms / 1000.0

        # 吞吐量
        throughput = n / duration_sec if duration_sec > 0 else 0.0

        # 标准差
        mean = sum(response_times) / n
        variance = sum((x - mean) ** 2 for x in response_times) / (n - 1) if n > 1 else 0
        std_dev = variance ** 0.5

        return MetricAggregation(
            label=label or "ALL",
            sample_count=n,
            error_count=error_count,
            error_rate=round(error_count / n, 4) if n > 0 else 0,
            mean_ms=round(mean, 2),
            min_ms=sorted_rt[0],
            max_ms=sorted_rt[-1],
            median_ms=round(MetricsAggregator._percentile(sorted_rt, 50), 2),
            p90_ms=round(MetricsAggregator._percentile(sorted_rt, 90), 2),
            p95_ms=round(MetricsAggregator._percentile(sorted_rt, 95), 2),
            p99_ms=round(MetricsAggregator._percentile(sorted_rt, 99), 2),
            std_dev_ms=round(std_dev, 2),
            throughput_tps=round(throughput, 2),
            avg_bytes=round(sum(byte_sizes) / len(byte_sizes), 2) if byte_sizes else 0,
            avg_latency_ms=round(sum(latencies) / len(latencies), 2) if latencies else 0,
            avg_connect_ms=round(sum(connect_times) / len(connect_times), 2) if connect_times else 0,
            duration_sec=round(duration_sec, 2),
        )

    @staticmethod
    def aggregate_all(samples: list[SampleResult]) -> dict[str, MetricAggregation]:
        """按 label 分组聚合，并添加 ALL 总计"""
        result = {}

        # 按 label 分组
        groups: dict[str, list[SampleResult]] = {}
        for s in samples:
            groups.setdefault(s.label, []).append(s)

        # 每组聚合
        for lbl, group_samples in groups.items():
            result[lbl] = MetricsAggregator.aggregate(group_samples, lbl)

        # 总计
        result["ALL"] = MetricsAggregator.aggregate(samples, "ALL")

        return result

    @staticmethod
    def _percentile(sorted_data: list, p: float) -> float:
        """计算百分位数（最近秩插值法）"""
        n = len(sorted_data)
        if n == 0:
            return 0.0
        if n == 1:
            return float(sorted_data[0])
        # 最近秩法
        rank = (p / 100.0) * (n - 1)
        lower = int(rank)
        upper = lower + 1
        if upper >= n:
            return float(sorted_data[-1])
        frac = rank - lower
        return sorted_data[lower] * (1 - frac) + sorted_data[upper] * frac


# ─── 预热/稳态切分器 ───────────────────────────────────────

class PhaseSplitter:
    """
    预热/稳态自动切分器

    专利点：预热稳态可信度评估
    通过滑动窗口 CV 检测自动识别预热期和稳态期，
    仅对稳态期数据进行性能评估，提高结果可信度
    """

    def __init__(self, cv_threshold: float = 0.05, window_size: int = 10):
        """
        Args:
            cv_threshold: CV阈值，默认5%
            window_size: 滑动窗口大小
        """
        self.cv_threshold = cv_threshold
        self.window_size = window_size
        self._min_samples = window_size * 2  # 最少样本数（避免常量魔法数字）

    def split(self, samples: list[SampleResult]) -> list[PhaseResult]:
        """
        自动切分预热期和稳态期

        策略：
        1. 按时间排序所有采样
        2. 用滑动窗口计算响应时间CV
        3. 首次连续 window_size 个窗口 CV < 阈值 → 进入稳态
        4. 切分后分别聚合指标
        """
        if len(samples) < self._min_samples:
            # 样本太少，全部作为稳态
            return [PhaseResult(
                phase_name="steady",
                start_index=0,
                end_index=len(samples),
                sample_count=len(samples),
            )]

        sorted_samples = sorted(samples, key=lambda s: s.timestamp)
        response_times = [s.elapsed for s in sorted_samples]

        # 滑动窗口检测稳态起点
        steady_start = self._detect_steady_start(response_times)

        phases = []

        # 预热期
        if steady_start > 0:
            warmup_samples = sorted_samples[:steady_start]
            warmup_phase = PhaseResult(
                phase_name="warmup",
                start_index=0,
                end_index=steady_start,
                sample_count=len(warmup_samples),
            )
            phases.append(warmup_phase)

        # 稳态期
        steady_samples = sorted_samples[steady_start:]
        steady_phase = PhaseResult(
            phase_name="steady",
            start_index=steady_start,
            end_index=len(sorted_samples),
            sample_count=len(steady_samples),
        )
        phases.append(steady_phase)

        return phases

    def _detect_steady_start(self, response_times: list[int]) -> int:
        """
        检测稳态起始索引

        策略：连续 window_size 个窗口的 CV 均 < 阈值
        """
        n = len(response_times)
        consecutive_stable = 0
        target_consecutive = self.window_size

        for i in range(n - self.window_size + 1):
            window = response_times[i:i + self.window_size]
            cv = self._calculate_cv(window)

            if cv < self.cv_threshold:
                consecutive_stable += 1
                if consecutive_stable >= target_consecutive:
                    # 稳态起点 = 第一个稳定窗口的起始位置
                    return max(0, i - target_consecutive + 1)
            else:
                consecutive_stable = 0

        # 未检测到稳态，返回 0（全部作为稳态处理）
        return 0

    @staticmethod
    def _calculate_cv(data: list) -> float:
        """计算变异系数"""
        if len(data) < 2:
            return float("inf")
        mean = sum(data) / len(data)
        if mean == 0:
            return float("inf")
        variance = sum((x - mean) ** 2 for x in data) / (len(data) - 1)
        std = variance ** 0.5
        return std / abs(mean)


# ─── JMeter 控制器 ─────────────────────────────────────────

class JMeterController:
    """
    S7.2 JMeter控制器
    调用JMeter CLI执行性能测试，解析结果

    完整流程：
    1. 生成/接收 JMX 文件
    2. 非GUI模式执行 JMeter
    3. 解析 JTL 结果文件
    4. 聚合性能指标
    5. 自动切分预热/稳态期
    """

    # 默认超时（秒）—— JMeter 执行上限，超过即 kill
    # 轻量模式(duration=60) + 启动/收尾余量
    DEFAULT_TIMEOUT_SEC: int = 180

    def __init__(self, jmeter_path: str = "D:\\jmeter\\jmeter\\bin"):
        self.jmeter_path = jmeter_path
        self._jtl_parser = JTLParser()
        self._aggregator = MetricsAggregator()
        self._phase_splitter = PhaseSplitter()

    # ─── 执行测试 ───────────────────────────────────────

    def execute(self, jmx_path: str, output_dir: str = "",
                jtl_path: str = "", log_path: str = "",
                non_gui: bool = True,
                jmeter_props: dict[str, str] | None = None,
                auto_parse: bool = True) -> JMeterResult:
        """
        执行JMeter测试

        Args:
            jmx_path: JMX文件路径
            output_dir: 输出目录
            jtl_path: 结果JTL文件路径
            log_path: 日志文件路径
            non_gui: 是否非GUI模式
            jmeter_props: 额外JMeter属性 (-Jkey=value)
            auto_parse: 执行后是否自动解析JTL

        Returns:
            JMeterResult 执行结果
        """
        result = JMeterResult()

        # 规范化路径（相对路径转绝对路径，避免 cwd 不一致导致失败）
        jmx_path = str(Path(jmx_path).resolve())

        # 自动生成输出路径
        if not output_dir:
            output_dir = str(Path(jmx_path).parent / "results")
        output_dir = str(Path(output_dir).resolve())
        Path(output_dir).mkdir(parents=True, exist_ok=True)

        if not jtl_path:
            jtl_path = str(Path(output_dir) / f"result_{int(time.time())}.jtl")
        if not log_path:
            log_path = str(Path(output_dir) / f"jmeter_{int(time.time())}.log")

        # 构建命令
        jmeter_bin = str(Path(self.jmeter_path) / "jmeter.bat")
        
        # 路径安全校验
        if not Path(jmeter_bin).is_file():
            result.error_message = f"JMeter可执行文件未找到: {jmeter_bin}"
            return result
        
        cmd = [jmeter_bin]

        if non_gui:
            cmd.append("-n")

        cmd.extend(["-t", jmx_path])
        cmd.extend(["-l", jtl_path])
        cmd.extend(["-j", log_path])

        # 注意：不使用 -d 参数！JMeter 的 -d 是指定 JMeter 主目录（不是输出目录），
        # 传入自定义路径会导致 CannotResolveClassException: jmeterTestPlan

        # 额外属性
        if jmeter_props:
            for k, v in jmeter_props.items():
                cmd.append(f"-J{k}={v}")

        result.jtl_path = jtl_path
        result.log_path = log_path

        # 执行（用 Popen + communicate 避免 capture_output 管道阻塞）
        # Windows: .bat 文件需要通过 shell=True 调用，且路径带空格需用双引号保护
        # stdin=DEVNULL 避免 jmeter.bat 出错时 PAUSE 命令阻塞等待输入
        proc = None
        import platform
        is_windows = platform.system() == "Windows"
        if is_windows:
            # 拼成带引号的命令字符串，通过 shell=True 让 cmd.exe 正确解析
            parts = [f'"{c}"' if (" " in str(c) or not str(c)) else str(c) for c in cmd]
            final_cmd: str | list = " ".join(parts)
        else:
            final_cmd = cmd
        try:
            proc = subprocess.Popen(
                final_cmd,
                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                stdin=subprocess.DEVNULL,
                text=True, encoding="utf-8", errors="replace",
                shell=is_windows,
            )
            try:
                stdout, stderr = proc.communicate(timeout=self.DEFAULT_TIMEOUT_SEC)
                result.exit_code = proc.returncode
                result.raw_output = (stdout or "") + (stderr or "")
                if proc.returncode != 0:
                    # 优先用 raw_output 里的错误信息，兜底用退出码
                    err_detail = result.raw_output.strip()[-500:] if result.raw_output.strip() else ""
                    result.error_message = (
                        f"JMeter执行失败，退出码: {proc.returncode}"
                        + (f"\n{err_detail}" if err_detail else "")
                    )
            except subprocess.TimeoutExpired:
                proc.kill()  # 超时立即杀死 JMeter 进程
                stdout, stderr = proc.communicate(timeout=10)  # 回收管道
                result.exit_code = -1
                result.raw_output = (stdout or "") + (stderr or "")
                result.error_message = f"JMeter执行超时({self.DEFAULT_TIMEOUT_SEC}s)，进程已终止"
        except FileNotFoundError:
            result.error_message = f"JMeter未找到: {jmeter_bin}"
        except Exception as e:
            if proc and proc.poll() is None:
                proc.kill()
            result.error_message = f"JMeter执行异常: {str(e)}"
        finally:
            if proc and proc.poll() is None:
                proc.kill()

        # 自动解析（即使超时，JTL 文件可能已写入部分数据）
        if auto_parse and Path(jtl_path).exists() and Path(jtl_path).stat().st_size > 0:
            self.parse_results(result)

        return result

    # ─── 结果解析 ───────────────────────────────────────

    def parse_results(self, result: JMeterResult) -> JMeterResult:
        """
        解析 JTL 文件，填充 samples / metrics / phases

        可独立调用（对已有 JTL 文件做离线分析）
        """
        if not result.jtl_path or not Path(result.jtl_path).exists():
            result.error_message = f"JTL文件不存在: {result.jtl_path}"
            return result

        # 1. 解析采样数据
        result.samples = self._jtl_parser.parse(result.jtl_path)

        if not result.samples:
            result.error_message = "JTL文件解析为空"
            return result

        # 2. 指标聚合
        result.metrics = self._aggregator.aggregate_all(result.samples)

        # 3. 预热/稳态切分（按时间排序后切分）
        # PhaseSplitter.split() 内部会对 samples 按时间排序，
        # 返回的 start_index/end_index 是排序后数组的索引，
        # 所以 phase_samples 必须从排序后数组中取，不能用原始未排序列表。
        sorted_samples = sorted(result.samples, key=lambda s: s.timestamp)
        result.phases = self._phase_splitter.split(result.samples)

        # 对每个阶段也做指标聚合（从排序后数组取子集）
        for phase in result.phases:
            phase_samples = sorted_samples[phase.start_index:phase.end_index]
            phase.metrics = self._aggregator.aggregate_all(phase_samples)

        # 4. 总时长
        if result.samples:
            timestamps = [s.timestamp for s in result.samples]
            result.total_duration_sec = round(
                (max(timestamps) - min(timestamps)) / 1000.0, 2
            )

        return result

    # ─── 离线分析 ───────────────────────────────────────

    def analyze_jtl(self, jtl_path: str) -> JMeterResult:
        """
        离线分析已有的 JTL 文件

        Args:
            jtl_path: JTL 文件路径

        Returns:
            完整的 JMeterResult（含解析、聚合、切分）
        """
        result = JMeterResult(
            exit_code=0,
            jtl_path=jtl_path,
        )
        return self.parse_results(result)

    # ─── 辅助方法 ───────────────────────────────────────

    def check_jmeter_available(self) -> bool:
        """检查JMeter是否可用"""
        jmeter_bin = Path(self.jmeter_path) / "jmeter.bat"
        return jmeter_bin.exists()

    def get_version(self) -> str:
        """获取JMeter版本"""
        try:
            jmeter_bin = str(Path(self.jmeter_path) / "jmeter.bat")
            proc = subprocess.run(
                [jmeter_bin, "--version"], capture_output=True, text=True, timeout=30
            )
            # JMeter 版本信息通常在 stderr 中
            output = proc.stdout + proc.stderr
            for line in output.split("\n"):
                if "Version" in line:
                    return line.strip()
            return output[:200].strip()
        except Exception:
            return "unknown"

    def get_summary(self, result: JMeterResult) -> dict:
        """
        获取结果摘要（用于报告/展示）

        Returns:
            {
                "total_samples": int,
                "total_errors": int,
                "error_rate": float,
                "mean_response_time": float,
                "p95_response_time": float,
                "p99_response_time": float,
                "throughput_tps": float,
                "duration_sec": float,
                "phases": [{"name": str, "samples": int, "mean_ms": float}],
                "by_label": [{label, samples, error_rate, mean_ms, p95_ms}]
            }
        """
        all_metrics = result.metrics.get("ALL")
        if not all_metrics:
            return {"error": "no metrics available"}

        summary = {
            "total_samples": all_metrics.sample_count,
            "total_errors": all_metrics.error_count,
            "error_rate": all_metrics.error_rate,
            "mean_response_time_ms": all_metrics.mean_ms,
            "p95_response_time_ms": all_metrics.p95_ms,
            "p99_response_time_ms": all_metrics.p99_ms,
            "throughput_tps": all_metrics.throughput_tps,
            "duration_sec": all_metrics.duration_sec,
            "phases": [],
            "by_label": [],
        }

        # 阶段信息
        for phase in result.phases:
            phase_all = phase.metrics.get("ALL")
            summary["phases"].append({
                "name": phase.phase_name,
                "samples": phase.sample_count,
                "mean_ms": phase_all.mean_ms if phase_all else 0,
                "p95_ms": phase_all.p95_ms if phase_all else 0,
            })

        # 按 label 明细
        for label, m in result.metrics.items():
            if label == "ALL":
                continue
            summary["by_label"].append({
                "label": m.label,
                "samples": m.sample_count,
                "error_rate": m.error_rate,
                "mean_ms": m.mean_ms,
                "p95_ms": m.p95_ms,
                "p99_ms": m.p99_ms,
                "throughput_tps": m.throughput_tps,
            })

        return summary
