"""
数据管理器（Data Manager）
=======================
封装工作数据更新逻辑和阶段产出保存。

从 engine.py 拆分出来，使主引擎文件更简洁。
"""

from typing import Optional
from .context import AgentContext, WorkingData
from .tools.base import ToolResult
from .memory.manager import MemoryManager
from .stage_manager import StageManager


class DataManager:
    """数据管理器：负责根据工具执行结果更新 WorkingData"""

    def __init__(
        self,
        memory: MemoryManager,
        stage_manager: StageManager,
        log_fn: callable,
    ):
        self.memory = memory
        self.stage_manager = stage_manager
        self._log = log_fn

    # ────────────────────────────────────────
    # WorkingData 更新
    # ────────────────────────────────────────

    def update_working_data(
        self, tool_name: str, result: ToolResult, ctx: AgentContext
    ) -> None:
        """根据工具执行结果更新工作数据（映射表驱动，新增工具只需加一行配置）"""
        wd = ctx.working_data
        data = result.data

        if data is None:
            return

        # ===== 工具 → WorkingData 字段映射表 =====
        TOOL_DATA_MAP: dict = {
            # S1
            "s1_parse_config":          ("project_config",     False, "s1_config"),
            "s1_extract_requirements": ("requirements",       True,   None),
            "s1_classify_project":      ("classification",     False,  None),
            "s1_configure_weights":     ("weight_config",      False,  None),
            "s1_analyze_changes":       ("change_analysis",    False,  None),
            # S2
            "s2_generate_strategy":     ("strategy",           False, "s2_strategy"),
            "s2_trim_scope":            ("scope",              False,  None),
            "s2_estimate_resources":    ("resource_estimate",  False, "s2_complete"),
            # S3
            "s3_parse_openapi":         ("openapi_result",     False,  None),
            "s3_generate_api_cases":    ("api_cases",         True,   None),
            "s3_generate_ui_cases":      ("ui_cases",          True,   None),
            "s3_generate_perf_cases":    ("perf_scenarios",    True,   None),
            "s3_generate_security_cases":("security_cases",    True,   None),
            # S4
            "s4_check_connectivity":    ("connectivity",       False,  None),
            "s4_prebuild_auth":         ("auth_pool",          False,  None),
            "s4_check_health":           ("health",             False,  None),
            # S5
            "s5_execute_ui_tests":      ("ui_results",         False, "S5"),
            # S6
            "s6_execute_api_tests":     ("api_results",        False, "S6"),
            # S7
            "s7_run_performance":       ("perf_results",       False,  None),
            "s7_analyze_stability":     ("stability_results",  False,  None),
            "s7_analyze_bottleneck":    ("bottleneck_results", False, "S7"),
            # S8
            "s8_run_security_scan":     ("zap_results",        False,  None),
            "s8_detect_business_vulns": ("business_vulns",    True,   None),
            "s8_filter_false_positives":("filtered_alerts",   True,   None),
            "s8_build_attack_chains":   ("attack_chains",      True,  "S8"),
            # S9
            "s9_aggregate_results":     ("aggregated_result",  False,  None),
            "s9_evaluate_quality":      ("quality_score",      False,  None),
            "s9_assess_risk":           ("risk_assessment",    False,  None),
            "s9_decide_release":        ("release_decision",   False, "S9"),
            # S10
            "s10_assemble_report":      ("report_data",        False,  None),
        }

        # S2 中间阶段标记（不完成整阶段）
        S2_SUBSTAGE_MEMORY = {
            "s1_config":    ("S1", "running",   "配置解析完成"),
            "s2_strategy":   ("S2", "running",   "策略生成中"),
            "s2_complete":   ("S2", "completed", "测试规划完成"),
        }

        # S10 特殊处理（报告文件）
        if tool_name in ("s10_generate_docx", "s10_generate_html", "s10_generate_dashboard"):
            if not wd.report_files:
                wd.report_files = {}
            wd.report_files[tool_name.replace("s10_generate_", "")] = data
            self.memory.working.update_stage("S10", "completed", summary="报告生成完成")
            self.stage_manager.on_stage_complete(ctx, "S10")
        elif tool_name in TOOL_DATA_MAP:
            field_name, ensure_list, stage_key = TOOL_DATA_MAP[tool_name]
            value = data if isinstance(data, list) or not ensure_list else [data]
            setattr(wd, field_name, value)

            # 阶段完成处理
            if stage_key:
                if stage_key in S2_SUBSTAGE_MEMORY:
                    stage, status, summary = S2_SUBSTAGE_MEMORY[stage_key]
                    self.memory.working.update_stage(stage, status, summary=summary)
                    if status == "completed":
                        self.stage_manager.on_stage_complete(ctx, stage)
                else:
                    # S5/S6/S7/S8/S9 的 on_complete_stage
                    stage = stage_key
                    summaries = {
                        "S5": "UI测试完成", "S6": "API测试完成",
                        "S7": "性能测试完成", "S8": "安全测试完成",
                        "S9": "评估决策完成",
                    }
                    self.memory.working.update_stage(
                        stage, "completed", summary=summaries.get(stage, "")
                    )
                    self.stage_manager.on_stage_complete(ctx, stage)

        # 同步到工作记忆
        self.memory.working.set_data(tool_name, data, source=tool_name)

    # ────────────────────────────────────────
    # 阶段产出保存
    # ────────────────────────────────────────

    def save_stage_artifact(self, tool_name: str, data) -> None:
        """将阶段产出自动保存到 shared/data/ 目录"""
        from .config import STAGE_ARTIFACT_MAP
        filename = STAGE_ARTIFACT_MAP.get(tool_name)
        if not filename or not data:
            return
        try:
            from .shared import get_run_dir
            _run = get_run_dir()
            if not _run:
                return
            data_dir = _run / "shared" / "data"
            data_dir.mkdir(parents=True, exist_ok=True)
            filepath = data_dir / filename
            # data 可能是 dict 或 ToolResult.data
            if hasattr(data, "to_dict"):
                data = data.to_dict()
            if isinstance(data, dict):
                import json
                with open(filepath, "w", encoding="utf-8") as f:
                    json.dump(data, f, ensure_ascii=False, indent=2)
            else:
                with open(filepath, "w", encoding="utf-8") as f:
                    f.write(str(data))
            self._log(f"   [💾] 阶段产出已保存: {filepath}")
        except Exception as e:
            self._log(f"   [WARN] 保存阶段产出失败: {e}")
