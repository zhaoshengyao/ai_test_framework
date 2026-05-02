"""
S7 - 性能测试工具集
==================
将 S7 阶段的 4 个模块封装为 BaseTool 子类

工具列表：
- generate_jmx: 生成 JMeter .jmx 文件
- run_performance: 执行 JMeter 性能测试
- analyze_stability: CV 稳态检测
- analyze_bottleneck: 偏相关瓶颈分析
"""

from typing import Any, Optional

from .base import BaseTool, ToolResult


def _import_s7():
    from skills.s7_performance import (
        JMXGenerator, JMeterController, CVStabilityDetector, PartialCorrelationAnalyzer,
    )
    return JMXGenerator, JMeterController, CVStabilityDetector, PartialCorrelationAnalyzer


class GenerateJMXTool(BaseTool):
    """生成 JMeter .jmx 文件"""
    
    name = "s7_generate_jmx"
    description = (
        "从性能测试场景自动生成 JMeter .jmx 文件，支持多线程组、HTTP采样器、断言等配置。"
        "【重要】为避免超时，请使用轻量参数：threads=10, ramp_up=10, duration=60。"
    )
    parameters = {
        "type": "object",
        "properties": {
            "base_url": {
                "type": "string",
                "description": "目标系统基础 URL"
            },
            "endpoints": {
                "type": "array",
                "description": "API 端点列表，每个包含 path/method/params 等"
            },
            "threads": {
                "type": "integer",
                "description": "并发线程数，推荐 10（轻量快速）"
            },
            "ramp_up": {
                "type": "integer",
                "description": "Ramp-up 时间（秒），推荐 10"
            },
            "duration": {
                "type": "integer",
                "description": "持续时间（秒），推荐 60（避免超时）"
            },
            "think_time_ms": {
                "type": "integer",
                "description": "思考时间（毫秒），默认 1000"
            },
            "output_path": {
                "type": "string",
                "description": "输出 .jmx 文件路径"
            }
        },
        "required": ["base_url", "endpoints"]
    }
    
    def execute(self, **kwargs) -> ToolResult:
        try:
            JMXGenerator, *_ = _import_s7()
            generator = JMXGenerator()
            
            # output_path 兜底：默认放到 run_dir/perf/
            output_path = kwargs.get("output_path", "")
            if not output_path:
                try:
                    from shared import get_run_dir
                    _run = get_run_dir()
                    if _run:
                        output_path = str(_run / "perf" / "performance_test.jmx")
                except Exception:
                    pass
            
            jmx_path = generator.generate_from_api_endpoints(
                base_url=kwargs.get("base_url", ""),
                endpoints=kwargs.get("endpoints", []),
                threads=kwargs.get("threads", 10),
                ramp_up=kwargs.get("ramp_up", 10),
                duration=kwargs.get("duration", 60),
                think_time_ms=kwargs.get("think_time_ms", 1000),
                output_path=output_path,
            )
            
            return ToolResult(
                success=True,
                data={"jmx_path": jmx_path},
                summary=f"JMX 文件生成完成: {jmx_path}",
                artifacts={"jmx_path": jmx_path}
            )
        except Exception as e:
            return ToolResult(success=False, error=f"JMX 生成失败: {e}")


class RunPerformanceTool(BaseTool):
    """执行 JMeter 性能测试"""
    
    name = "s7_run_performance"
    description = "调用 JMeter 执行性能测试，解析 JTL 结果，聚合性能指标，自动切分预热/稳态期"
    parameters = {
        "type": "object",
        "properties": {
            "jmx_path": {
                "type": "string",
                "description": "JMeter .jmx 文件路径"
            },
            "output_dir": {
                "type": "string",
                "description": "输出目录"
            },
            "non_gui": {
                "type": "boolean",
                "description": "是否非 GUI 模式运行，默认 true"
            },
            "auto_parse": {
                "type": "boolean",
                "description": "是否自动解析 JTL 结果，默认 true"
            },
            "jmeter_props": {
                "type": "object",
                "description": "额外的 JMeter 属性"
            }
        },
        "required": ["jmx_path"]
    }
    
    def execute(self, **kwargs) -> ToolResult:
        try:
            _, JMeterController, *_ = _import_s7()
            controller = JMeterController()
            
            # output_dir 兜底：默认放到 run_dir/perf/
            output_dir = kwargs.get("output_dir", "")
            if not output_dir:
                try:
                    from shared import get_run_dir
                    _run = get_run_dir()
                    if _run:
                        output_dir = str(_run / "perf")
                except Exception:
                    pass
            
            result = controller.execute(
                jmx_path=kwargs.get("jmx_path", ""),
                output_dir=output_dir,
                non_gui=kwargs.get("non_gui", True),
                auto_parse=kwargs.get("auto_parse", True),
                jmeter_props=kwargs.get("jmeter_props"),
            )
            
            # 从 JMeterResult 正确提取数据
            success = result.exit_code == 0 and not result.error_message
            all_metrics = result.metrics.get("ALL") if result.metrics else None
            total_samples = all_metrics.sample_count if all_metrics else len(result.samples)
            error_rate = all_metrics.error_rate if all_metrics else 0
            
            return ToolResult(
                success=success,
                data={
                    "exit_code": result.exit_code,
                    "total_samples": total_samples,
                    "error_rate": error_rate,
                    "error_message": result.error_message or "",
                    "jtl_path": result.jtl_path,
                    "total_duration_sec": result.total_duration_sec,
                },
                summary=f"性能测试执行完成: {total_samples} 样本, 错误率 {error_rate:.1%}" if success
                        else f"性能测试失败: {result.error_message}",
                artifacts={"jmx_path": kwargs.get("jmx_path", "")}
            )
        except Exception as e:
            return ToolResult(success=False, error=f"性能测试执行失败: {e}")


class AnalyzeStabilityTool(BaseTool):
    """CV 稳态检测"""
    
    name = "s7_analyze_stability"
    description = "通过变异系数(CV)和趋势检测判断性能指标是否进入稳态，评估稳态可信度，支持异常值过滤"
    parameters = {
        "type": "object",
        "properties": {
            "samples": {
                "type": "array",
                "items": {"type": "number"},
                "description": "性能指标采样数据列表"
            },
            "warmup_ratio": {
                "type": "number",
                "description": "预热期占比（0-1），默认 0.0（自动检测）"
            }
        },
        "required": ["samples"]
    }
    
    def execute(self, **kwargs) -> ToolResult:
        try:
            _, _, CVStabilityDetector, _ = _import_s7()
            detector = CVStabilityDetector()
            
            samples = kwargs.get("samples", [])
            warmup_ratio = kwargs.get("warmup_ratio", 0.0)
            
            result = detector.detect(samples, warmup_ratio)
            
            is_stable = result.is_stable if hasattr(result, 'is_stable') else True
            cv_value = result.cv_value if hasattr(result, 'cv_value') else 0
            confidence = result.confidence if hasattr(result, 'confidence') else 1.0
            
            return ToolResult(
                success=True,
                data={"is_stable": is_stable, "cv_value": cv_value, "confidence": confidence},
                summary=f"稳态检测完成: {'稳态 ✅' if is_stable else '非稳态 ❌'}，CV={cv_value:.4f}，可信度={confidence:.2f}"
            )
        except Exception as e:
            return ToolResult(success=False, error=f"稳态检测失败: {e}")


class AnalyzeBottleneckTool(BaseTool):
    """偏相关瓶颈分析"""
    
    name = "s7_analyze_bottleneck"
    description = "利用偏相关分析定位性能瓶颈指标，排除虚假相关，支持 VIF 共线性检测和 Fisher Z 置信区间"
    parameters = {
        "type": "object",
        "properties": {
            "metrics_data": {
                "type": "object",
                "description": "性能指标数据，键为指标名，值为数值列表"
            },
            "target": {
                "type": "string",
                "description": "目标指标名（如 response_time），默认 response_time"
            }
        },
        "required": ["metrics_data"]
    }
    
    def execute(self, **kwargs) -> ToolResult:
        try:
            _, _, _, PartialCorrelationAnalyzer = _import_s7()
            analyzer = PartialCorrelationAnalyzer()
            
            metrics_data = kwargs.get("metrics_data", {})
            target = kwargs.get("target", "response_time")
            
            result = analyzer.analyze(metrics_data, target)
            
            bottlenecks = len(result.bottlenecks) if hasattr(result, 'bottlenecks') else 0
            top_indicator = (result.bottlenecks[0].metric_name if hasattr(result, 'bottlenecks') and result.bottlenecks
                           else "none")
            
            return ToolResult(
                success=True,
                data={"bottleneck_count": bottlenecks, "top_indicator": top_indicator,
                      "target": target},
                summary=f"瓶颈分析完成: 发现 {bottlenecks} 个瓶颈指标，首要: {top_indicator}"
            )
        except Exception as e:
            return ToolResult(success=False, error=f"瓶颈分析失败: {e}")


def get_s7_tools() -> list[BaseTool]:
    """获取 S7 阶段所有工具实例"""
    return [
        GenerateJMXTool(),
        RunPerformanceTool(),
        AnalyzeStabilityTool(),
        AnalyzeBottleneckTool(),
    ]
