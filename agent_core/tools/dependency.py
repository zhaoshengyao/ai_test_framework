"""
Tool 参数依赖注入
================
解决核心问题：Tool 执行时如何获取前序步骤的产出数据

设计思路：
1. 每个工具声明自己的依赖（从哪些 WorkingData 字段取输入）
2. 执行时自动从 WorkingData 注入依赖参数
3. LLM 不需要手动传递前序数据，只需传必要的新参数
4. 支持 optional 依赖（有则注入，无则忽略）

示例：
  generate_api_cases 依赖 openapi_result
  → 执行时自动从 WorkingData.openapi_result 注入
  → LLM 只需调用 generate_api_cases() 即可，不必手动传 openapi_result
"""

import logging
from dataclasses import dataclass, field
from typing import Any, Optional, Callable

logger = logging.getLogger(__name__)

# ========== 统一工具输出映射表（单一真理源）==========
# 所有模块的 tool→field 映射都从这里读取，消除重复维护
# format: tool_name -> set of WorkingData field names that this tool writes to
UNIFIED_TOOL_OUTPUT_MAP: dict[str, set[str]] = {
    # S1
    "s1_parse_config": {"project_config"},
    "s1_extract_requirements": {"requirements"},
    "s1_classify_project": {"classification"},
    "s1_configure_weights": {"weight_config"},
    "s1_analyze_changes": {"change_analysis"},
    "s1_output_requirement": set(),
    # S2
    "s2_generate_strategy": {"strategy"},
    "s2_trim_scope": {"scope"},
    "s2_rank_priorities": set(),
    "s2_estimate_resources": {"resource_estimate"},
    # S3
    "s3_generate_api_cases": {"api_cases"},
    "s3_generate_ui_cases": {"ui_cases"},
    "s3_generate_perf_cases": {"perf_scenarios"},
    "s3_generate_security_cases": {"security_checks"},
    "s3_parse_openapi": {"openapi_result"},
    "s3_validate_cases": set(),
    # S4
    "s4_check_connectivity": {"connectivity"},
    "s4_prebuild_auth": {"auth_pool"},
    "s4_check_health": {"health"},
    # S5
    "s5_locate_element": set(),
    "s5_heal_locator": set(),
    "s5_execute_ui_tests": {"ui_results"},
    # S6
    "s6_build_request": set(),
    "s6_execute_api_tests": {"api_results"},
    "s6_evaluate_assertions": set(),
    "s6_manage_auth": set(),
    # S7
    "s7_generate_jmx": set(),
    "s7_run_performance": {"perf_results"},
    "s7_analyze_stability": {"stability_results"},
    "s7_analyze_bottleneck": {"bottleneck_results"},
    # S8
    "s8_run_security_scan": {"zap_results"},
    "s8_detect_business_vulns": {"business_vulns"},
    "s8_filter_false_positives": {"filtered_alerts"},
    "s8_build_attack_chains": {"attack_chains"},
    # S9
    "s9_aggregate_results": {"aggregated_result"},
    "s9_evaluate_quality": {"quality_score"},
    "s9_assess_risk": {"risk_assessment"},
    "s9_decide_release": {"release_decision"},
    # S10
    "s10_assemble_report": {"report_data"},
    "s10_generate_docx": {"report_files"},
    "s10_generate_html": {"report_files"},
    "s10_generate_dashboard": {"report_files"},
    "s10_save_knowledge": set(),
    # Extra
    "ask_user": set(),
    "analyze_error": set(),
    "adjust_strategy": set(),
    "summarize_progress": set(),
}

# 阶段→字段映射（从 UNIFIED_TOOL_OUTPUT_MAP 自动派生）
STAGE_FIELDS: dict[str, set[str]] = {}
for _tool, _fields in UNIFIED_TOOL_OUTPUT_MAP.items():
    if _tool.startswith("s") and "_" in _tool:
        _stage = _tool.split("_")[0]  # "s1", "s2", etc.
        if _stage not in STAGE_FIELDS:
            STAGE_FIELDS[_stage] = set()
        STAGE_FIELDS[_stage].update(_fields)

# 阶段→主键字段映射（用于判断阶段是否完成）
STAGE_PRIMARY: dict[str, str] = {
    "s1": "project_config",
    "s2": "strategy",
    "s3": "api_cases",
    "s4": "connectivity",
    "s5": "ui_results",
    "s6": "api_results",
    "s7": "perf_results",
    "s8": "zap_results",
    "s9": "release_decision",
    "s10": "report_files",
}

# 导入辅助：获取阶段所有字段
def get_stage_fields(stage: str) -> set[str]:
    """获取阶段的所有输出字段"""
    return STAGE_FIELDS.get(stage.lower(), set())


@dataclass
class DependencySpec:
    """依赖规格"""
    source_field: str           # WorkingData 中的字段名
    param_name: str             # 注入到工具参数中的名称
    required: bool = True       # 是否必需（必需缺失时报错）
    transform: Optional[Callable] = None  # 可选的数据转换函数
    description: str = ""       # 依赖描述（用于日志）


class ToolDependencyManager:
    """
    工具依赖管理器
    
    核心职责：
    1. 管理每个工具的依赖声明
    2. 执行时自动从 WorkingData 注入参数
    3. 检查依赖是否满足
    4. 提供依赖缺失时的友好提示
    """
    
    def __init__(self):
        # tool_name -> list[DependencySpec]
        self._deps: dict[str, list[DependencySpec]] = {}
        self._setup_default_dependencies()
    
    def register(self, tool_name: str, dependencies: list[DependencySpec]) -> None:
        """注册工具的依赖"""
        self._deps[tool_name] = dependencies
        logger.debug(f"注册依赖: {tool_name} → {[d.param_name for d in dependencies]}")
    
    def get_dependencies(self, tool_name: str) -> list[DependencySpec]:
        """获取工具的依赖声明"""
        return self._deps.get(tool_name, [])
    
    def inject(
        self,
        tool_name: str,
        arguments: dict,
        working_data: Any,
    ) -> tuple[dict, list[str]]:
        """
        从 WorkingData 注入依赖参数
        
        Args:
            tool_name: 工具名称
            arguments: LLM 传入的原始参数
            working_data: WorkingData 实例
            
        Returns:
            (merged_args, errors)
            - merged_args: 合并后的参数（原始 + 注入）
            - errors: 缺失的必需依赖列表
        """
        deps = self._deps.get(tool_name, [])
        if not deps:
            return arguments, []
        
        merged = dict(arguments)
        errors = []
        
        for dep in deps:
            # 如果 LLM 已经提供了该参数，不覆盖
            if dep.param_name in merged and merged[dep.param_name] is not None:
                continue
            
            # 从 WorkingData 取值
            value = getattr(working_data, dep.source_field, None)
            
            if value is None or (isinstance(value, (list, dict)) and len(value) == 0):
                if dep.required:
                    errors.append(
                        f"必需依赖缺失: {dep.param_name}（来自 WorkingData.{dep.source_field}）"
                    )
                continue
            
            # 可选转换
            if dep.transform:
                try:
                    value = dep.transform(value)
                except Exception as e:
                    if dep.required:
                        errors.append(f"依赖转换失败: {dep.param_name}: {e}")
                    continue
            
            merged[dep.param_name] = value
            logger.debug(f"注入依赖: {tool_name}.{dep.param_name} ← WorkingData.{dep.source_field}")
        
        return merged, errors
    
    def check_readiness(self, tool_name: str, working_data: Any) -> tuple[bool, list[str]]:
        """
        检查工具是否具备执行条件（所有必需依赖是否满足）
        
        Returns:
            (ready, missing_deps)
        """
        deps = self._deps.get(tool_name, [])
        if not deps:
            return True, []
        
        missing = []
        for dep in deps:
            if not dep.required:
                continue
            value = getattr(working_data, dep.source_field, None)
            if value is None or (isinstance(value, (list, dict)) and len(value) == 0):
                missing.append(dep.param_name)
        
        return len(missing) == 0, missing
    
    def get_execution_order(self, available_tools: list[str]) -> list[list[str]]:
        """
        基于依赖关系计算可并行执行的层级
        
        Returns:
            按层级排列的工具列表（同一层可并行执行）
        """
        # 计算每个工具的依赖字段
        tool_dep_fields: dict[str, set[str]] = {}
        for tool_name in available_tools:
            deps = self._deps.get(tool_name, [])
            tool_dep_fields[tool_name] = {d.source_field for d in deps if d.required}
        
        # 计算每个工具产出的字段
        # 从 _update_working_data 的映射中获取
        tool_output_fields: dict[str, set[str]] = {}
        for tool_name in available_tools:
            outputs = self._get_tool_outputs(tool_name)
            tool_output_fields[tool_name] = outputs
        
        # 拓扑排序（简化版：基于阶段优先级）
        stage_order = {
            "s1": 1, "s2": 2, "s3": 3, "s4": 4,
            "s5": 5, "s6": 5, "s7": 5, "s8": 5,
            "s9": 9, "s10": 10,
            "extra": 0,
        }
        
        def get_stage(name: str) -> int:
            if name.startswith("s") and "_" in name:
                try:
                    return stage_order.get(name.split("_")[0], 99)
                except (IndexError, ValueError):
                    return 99
            return stage_order.get("extra", 0)
        
        # 按阶段分组
        groups: dict[int, list[str]] = {}
        for tool_name in available_tools:
            stage = get_stage(tool_name)
            groups.setdefault(stage, []).append(tool_name)
        
        return [groups[k] for k in sorted(groups.keys())]
    
    def _get_tool_outputs(self, tool_name: str) -> set[str]:
        """获取工具产出的 WorkingData 字段（从统一映射表读取）"""
        return UNIFIED_TOOL_OUTPUT_MAP.get(tool_name, set())
    
    def _setup_default_dependencies(self) -> None:
        """注册所有工具的默认依赖"""
        
        # ===== S1: 无外部依赖 =====
        self.register("s1_parse_config", [])
        self.register("s1_extract_requirements", [])
        self.register("s1_classify_project", [
            DependencySpec("project_config", "project_config", required=False,
                          description="项目配置（辅助分类推断）"),
        ])
        self.register("s1_configure_weights", [
            DependencySpec("classification", "project_type", required=False,
                          transform=lambda c: c.get("project_type", "internal") if isinstance(c, dict) else "internal",
                          description="项目分类结果"),
        ])
        self.register("s1_analyze_changes", [])
        self.register("s1_output_requirement", [
            DependencySpec("project_config", "project_config", required=True),
            DependencySpec("requirements", "requirements", required=True),
            DependencySpec("weight_config", "weight_config", required=True),
            DependencySpec("change_analysis", "change_analysis", required=False),
        ])
        
        # ===== S2: 依赖 S1 =====
        self.register("s2_generate_strategy", [
            DependencySpec("classification", "project_type", required=False,
                          transform=lambda c: c.get("project_type", "internal") if isinstance(c, dict) else "internal"),
            DependencySpec("weight_config", "weight_config", required=False),
        ])
        self.register("s2_trim_scope", [
            DependencySpec("strategy", "strategy", required=False,
                          description="测试策略（辅助裁剪推断）"),
            DependencySpec("change_analysis", "change_analysis", required=False),
        ])
        self.register("s2_rank_priorities", [
            DependencySpec("strategy", "strategy", required=False),
            DependencySpec("requirements", "requirements", required=False),
        ])
        self.register("s2_estimate_resources", [
            DependencySpec("api_cases", "api_cases", required=False),
            DependencySpec("ui_cases", "ui_cases", required=False),
        ])
        
        # ===== S3: 依赖 S1 =====
        self.register("s3_parse_openapi", [
            DependencySpec("_base_url", "base_url", required=False,
                          description="目标系统URL，自动探测 /openapi.json（来自engine配置预加载）"),
            DependencySpec("_api_doc_type", "api_doc_type", required=False,
                          description="API文档类型：openapi/markdown/none（来自engine配置预加载）"),
            DependencySpec("_api_doc_url", "api_doc_url", required=False,
                          description="API文档路径（Markdown时用于解析端点，来自engine配置预加载）"),
            DependencySpec("project_config", "project_config", required=False),
        ])
        self.register("s3_generate_api_cases", [
            DependencySpec("openapi_result", "openapi_result", required=False),
            DependencySpec("requirements", "requirements", required=False),
            DependencySpec("strategy", "strategy", required=False),
        ])
        self.register("s3_generate_ui_cases", [
            DependencySpec("requirements", "requirements", required=False),
            DependencySpec("strategy", "strategy", required=False),
        ])
        self.register("s3_generate_perf_cases", [
            DependencySpec("api_cases", "endpoints", required=False,
                          transform=lambda cases: cases if isinstance(cases, list) else [],
                          description="API用例列表→endpoints参数（mock模式下从api_cases提取端点信息）"),
            DependencySpec("strategy", "strategy", required=False),
        ])
        self.register("s3_generate_security_cases", [
            DependencySpec("api_cases", "endpoints", required=False,
                          transform=lambda cases: cases if isinstance(cases, list) else [],
                          description="API用例列表→endpoints参数"),
            DependencySpec("strategy", "strategy", required=False),
        ])
        self.register("s3_validate_cases", [
            DependencySpec("api_cases", "api_cases", required=False),
            DependencySpec("ui_cases", "ui_cases", required=False),
        ])
        
        # ===== S4: 依赖 S1 =====
        # 关键修复：engine.py 配置预加载写入 _base_url（私有属性），
        # 依赖注入直接从 _base_url 读取，不再依赖 project_config 中间层
        self.register("s4_check_connectivity", [
            DependencySpec("_base_url", "base_url", required=False,
                          description="目标系统URL（来自engine配置预加载）"),
            DependencySpec("project_config", "project_config", required=False),
            DependencySpec("_api_doc_url", "api_doc_url", required=False,
                          description="API文档URL（来自engine配置预加载）"),
        ])
        self.register("s4_prebuild_auth", [
            DependencySpec("_base_url", "login_url", required=False,
                          description="目标系统URL→login_url（来自engine配置预加载）"),
            DependencySpec("project_config", "project_config", required=False),
        ])
        self.register("s4_check_health", [
            DependencySpec("_base_url", "base_url", required=False,
                          description="目标系统URL（来自engine配置预加载）"),
            DependencySpec("project_config", "project_config", required=False),
        ])
        
        # ===== S5: 依赖 S3 =====
        self.register("s5_locate_element", [
            DependencySpec("_base_url", "base_url", required=False,
                          description="目标系统URL"),
            DependencySpec("project_config", "project_config", required=False),
        ])
        self.register("s5_heal_locator", [
            DependencySpec("_base_url", "base_url", required=False,
                          description="目标系统URL"),
            DependencySpec("project_config", "project_config", required=False),
        ])
        self.register("s5_execute_ui_tests", [
            DependencySpec("ui_cases", "ui_cases", required=True),
            DependencySpec("_base_url", "base_url", required=False,
                          description="目标系统URL（来自engine配置预加载）"),
            DependencySpec("project_config", "project_config", required=False),
        ])
        
        # ===== S6: 依赖 S3+S4 =====
        self.register("s6_build_request", [
            DependencySpec("api_cases", "api_cases", required=False),
            DependencySpec("auth_pool", "auth_pool", required=False),
        ])
        self.register("s6_execute_api_tests", [
            DependencySpec("api_cases", "api_cases", required=True),
            DependencySpec("auth_pool", "auth_pool", required=False),
        ])
        self.register("s6_evaluate_assertions", [
            DependencySpec("api_results", "api_results", required=False),
        ])
        self.register("s6_manage_auth", [
            DependencySpec("_base_url", "base_url", required=False,
                          description="目标系统URL"),
            DependencySpec("project_config", "project_config", required=False),
        ])
        
        # ===== S7: 依赖 S3 =====
        self.register("s7_generate_jmx", [
            DependencySpec("_base_url", "base_url", required=False,
                          description="目标系统URL"),
            DependencySpec("perf_scenarios", "endpoints", required=False,
                          transform=lambda s: s if isinstance(s, list) else [],
                          description="性能场景→endpoints参数"),
        ])
        self.register("s7_run_performance", [
            DependencySpec("perf_scenarios", "jmx_path", required=False,
                          transform=lambda s: "./output/perf_test_plan.jmx" if s else "",
                          description="性能场景存在时自动生成jmx_path兜底（mock模式）"),
        ])
        self.register("s7_analyze_stability", [
            DependencySpec("perf_results", "samples", required=False,
                          transform=lambda r: r.get("samples", []) if isinstance(r, dict) else [],
                          description="性能结果→samples参数"),
        ])
        self.register("s7_analyze_bottleneck", [
            DependencySpec("perf_results", "metrics_data", required=False,
                          transform=lambda r: r.get("summary", {}) if isinstance(r, dict) else {},
                          description="性能结果→metrics_data参数"),
            DependencySpec("stability_results", "stability_results", required=False),
        ])
        
        # ===== S8: 依赖 S6+S3 =====
        self.register("s8_run_security_scan", [
            DependencySpec("_base_url", "base_url", required=False,
                          description="目标系统URL（ZAP扫描目标）"),
            DependencySpec("project_config", "project_config", required=False),
        ])
        self.register("s8_detect_business_vulns", [
            DependencySpec("api_results", "api_results", required=False),
            DependencySpec("auth_pool", "auth_pool", required=False),
        ])
        self.register("s8_filter_false_positives", [
            DependencySpec("zap_results", "zap_results", required=False),
            DependencySpec("business_vulns", "business_vulns", required=False),
        ])
        self.register("s8_build_attack_chains", [
            DependencySpec("filtered_alerts", "filtered_alerts", required=True),
        ])
        
        # ===== S9: 依赖 S5-S8 =====
        # 关键修复：s9_aggregate_results 的 schema required 是 execution_summaries，
        # 通过 WorkingData.execution_summaries 计算属性自动从各域结果组装
        self.register("s9_aggregate_results", [
            DependencySpec("execution_summaries", "execution_summaries", required=False,
                          description="各域执行摘要（WorkingData计算属性自动组装）"),
        ])
        self.register("s9_evaluate_quality", [
            DependencySpec("aggregated_result", "aggregated_result", required=True),
            DependencySpec("weight_config", "weight_config", required=False),
        ])
        self.register("s9_assess_risk", [
            DependencySpec("quality_score", "quality_score", required=True),
            DependencySpec("filtered_alerts", "security_findings", required=False,
                          description="安全发现列表（来自 s8 过滤后的告警）"),
        ])
        self.register("s9_decide_release", [
            DependencySpec("quality_score", "quality_score", required=True),
            DependencySpec("risk_assessment", "risk_assessment", required=True),
        ])
        
        # ===== S10: 依赖 S9 =====
        self.register("s10_assemble_report", [
            DependencySpec("aggregated_result", "report_data", required=False,
                          description="聚合结果→report_data参数（mock模式直接使用聚合结果）"),
            DependencySpec("quality_score", "quality_score", required=False),
            DependencySpec("risk_assessment", "risk_assessment", required=False),
            DependencySpec("release_decision", "release_decision", required=False),
            DependencySpec("ui_results", "ui_results", required=False),
            DependencySpec("api_results", "api_results", required=False),
            DependencySpec("perf_results", "perf_results", required=False),
            DependencySpec("zap_results", "zap_results", required=False),
        ])
        self.register("s10_generate_docx", [
            DependencySpec("report_data", "chapters", required=False,
                          description="报告数据→chapters参数"),
        ])
        self.register("s10_generate_html", [
            DependencySpec("report_data", "chapters", required=False,
                          description="报告数据→chapters参数"),
        ])
        self.register("s10_generate_dashboard", [
            DependencySpec("report_data", "report_data", required=True),
        ])
        self.register("s10_save_knowledge", [
            DependencySpec("report_data", "report_data", required=False),
        ])
        
        # ===== Extra Tools: 无严格依赖 =====
        self.register("ask_user", [])
        self.register("analyze_error", [])
        self.register("adjust_strategy", [
            DependencySpec("strategy", "current_strategy", required=False),
        ])
        self.register("summarize_progress", [])
