"""
Agent 配置与常量
=================
包含 AgentConfig、AgentResult 数据类，以及阶段-工具映射等常量。

此文件从 engine.py 拆分出来，便于独立使用和测试。
"""

from dataclasses import dataclass, field
from typing import Optional, Any, Callable, List
from .context import StepRecord, WorkingData


# 阶段→工具映射（统一维护，供 skip 检测和工具过滤复用）
STAGE_TOOL_MAP: dict[str, set[str]] = {
    "S1": {"s1_parse_config", "s1_extract_requirements", "s1_classify_project", "s1_configure_weights", "s1_analyze_changes", "s1_output_requirement"},
    "S2": {"s2_generate_strategy", "s2_trim_scope", "s2_rank_priorities", "s2_estimate_resources"},
    "S3": {"s3_parse_openapi", "s3_generate_api_cases", "s3_generate_ui_cases", "s3_generate_perf_cases", "s3_generate_security_cases", "s3_validate_cases"},
    "S4": {"s4_check_connectivity", "s4_prebuild_auth", "s4_check_health"},
    "S5": {"s5_locate_element", "s5_heal_locator", "s5_execute_ui_tests"},
    "S6": {"s6_build_request", "s6_execute_api_tests", "s6_evaluate_assertions", "s6_manage_auth"},
    "S7": {"s7_generate_jmx", "s7_run_performance", "s7_analyze_stability", "s7_analyze_bottleneck"},
    "S8": {"s8_run_security_scan", "s8_detect_business_vulns", "s8_filter_false_positives", "s8_build_attack_chains"},
    "S9": {"s9_aggregate_results", "s9_evaluate_quality", "s9_assess_risk", "s9_decide_release"},
    "S10": {"s10_assemble_report", "s10_generate_docx", "s10_generate_html", "s10_generate_dashboard", "s10_save_knowledge"},
}

ALL_STAGES = ["S1", "S2", "S3", "S4", "S5", "S6", "S7", "S8", "S9", "S10"]


@dataclass
class AgentConfig:
    """Agent 运行配置"""
    max_steps: int = 40              # 最大执行步数（S10 需要 5 个子步骤，30 不够）
    max_tokens_budget: int = 800000  # Token 预算
    retry_on_error: int = 2          # 工具调用失败重试次数
    verbose: bool = True             # 打印执行过程
    user_input_handler: Optional[Callable[[str], str]] = None  # 用户输入回调
    
    # v2.0 新增
    enable_planner: bool = True      # 启用规划器
    enable_memory: bool = True       # 启用记忆系统
    long_term_path: str = ""         # 长期记忆存储路径
    plan_first: bool = True          # 先规划再执行
    
    # P4 新增：异常模拟
    simulate_failures: bool = False  # 启用异常场景模拟
    failure_rate: float = 0.0        # 失败概率 (0.0-1.0)
    
    # P4 新增：事件系统
    enable_events: bool = True       # 启用事件系统
    event_bus: Optional[Any] = None  # 外部传入的 EventBus
    
    # P4 新增：断点续跑
    enable_checkpoint: bool = True   # 启用断点续跑
    resume_from: str = ""            # 快照路径（为空则自动检测 latest）
    checkpoint_dir: str = "./output/checkpoints"
    
    # P5 新增：流式输出
    enable_streaming: bool = False   # 启用流式输出（需要LLM支持）
    
    # P6 新增：决策模式
    decision_mode: str = "embedded"  # 驱动模式: embedded / external / hybrid
    external_host: str = "127.0.0.1" # 外部 Agent HTTP 地址
    external_port: int = 8765        # 外部 Agent HTTP 端口
    external_comm: str = "http"      # 通信方式: http / stdio
    hybrid_auto_approve: bool = False # 混合模式默认自动批准
    
    # 日志配置
    log_level: str = "INFO"           # 日志级别: DEBUG/INFO/WARNING/ERROR
    log_file: str = ""                # 日志文件路径（为空则不写文件）


@dataclass
class AgentResult:
    """Agent 执行结果"""
    success: bool
    summary: str
    steps: list[StepRecord] = field(default_factory=list)
    total_tokens: int = 0
    duration_seconds: float = 0
    working_data: Optional[WorkingData] = None
    error: str = ""
    plan: Optional[dict] = None      # v2.0: 执行计划
    memory_summary: Optional[dict] = None  # v2.0: 记忆摘要


# v2.0.22: 阶段产出自动保存映射
# 工具名 → 产出文件名
STAGE_ARTIFACT_MAP: dict[str, str] = {
    "s1_parse_config": "s1_project_config.json",
    "s1_classify_project": "s1_classification.json",
    "s1_configure_weights": "s1_weights.json",
    "s1_output_requirement": "s1_requirements.json",
    "s2_generate_strategy": "s2_test_strategy.json",
    "s3_parse_openapi": "s3_api_doc.json",
    "s3_generate_api_cases": "s3_api_cases.json",
    "s3_generate_ui_cases": "s3_ui_cases.json",
    "s3_generate_perf_cases": "s3_perf_scenarios.json",
    "s3_generate_security_cases": "s3_security_cases.json",
    "s6_execute_api_tests": "s6_api_results.json",
    "s7_run_performance": "s7_perf_results.json",
    "s9_aggregate_results": "s9_aggregation.json",
    "s9_evaluate_quality": "s9_quality_score.json",
    "s9_assess_risk": "s9_risk_assessment.json",
    "s9_decide_release": "s9_release_decision.json",
}
