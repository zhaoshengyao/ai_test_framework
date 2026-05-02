"""
阶段管理器（Stage Manager）
=======================
封装与阶段推断、阶段推进、阶段完成处理相关的逻辑。

从 engine.py 拆分出来，使主引擎文件更简洁。
"""

from typing import Optional, Callable, List, Tuple
from .context import AgentContext, WorkingData
from .events import EventBus, EventType
from .checkpoint import CheckpointManager
from .planner.planner import Plan

# 阶段→工具映射（从 config 导入）
from .config import STAGE_TOOL_MAP, ALL_STAGES


class StageManager:
    """阶段管理器：负责阶段推断、推进和完成处理"""

    def __init__(
        self,
        event_bus: Optional[EventBus] = None,
        checkpoint: Optional[CheckpointManager] = None,
        planner: Optional[object] = None,
    ):
        self.event_bus = event_bus
        self.checkpoint = checkpoint
        self.planner = planner

    # ─────────────────────────────────────────
    # 阶段推断
    # ─────────────────────────────────────────

    def infer_current_stage(self, ctx: AgentContext) -> str:
        """推断当前所在阶段（按顺序找到第一个未完成的阶段）"""
        wd = ctx.working_data

        stage_checks: List[Tuple[str, Callable[[], Optional[object]]]] = [
            ("S1", lambda: wd.project_config),
            ("S2", lambda: wd.strategy),
            ("S3", lambda: wd.api_cases),
            ("S4", lambda: wd.connectivity),
            ("S5", lambda: wd.ui_results),
            ("S6", lambda: wd.api_results),
            ("S7", lambda: wd.bottleneck_results or wd.stability_results),
            ("S8", lambda: wd.attack_chains or wd.filtered_alerts),
            ("S9", lambda: wd.release_decision),
            ("S10", lambda: wd.report_files),
        ]

        for stage, check_fn in stage_checks:
            val = check_fn()
            if val is None or (isinstance(val, (list, dict)) and len(val) == 0):
                return stage

        # 全部完成
        return "S10"

    # ─────────────────────────────────────────
    # 阶段推进
    # ─────────────────────────────────────────

    def force_advance_stage(self, ctx: AgentContext, current_stage: str) -> None:
        """强制将当前阶段标记为完成（空结果），让 infer_current_stage 推进到下一阶段"""
        wd = ctx.working_data
        advance_map = {
            "S1": ("project_config", {"forced": True, "reason": "空转超限"}),
            "S2": ("strategy", {"forced": True, "reason": "空转超限"}),
            "S3": ("api_cases", []),
            "S4": ("connectivity", {"status": "skipped", "reason": "空转超限"}),
            "S5": ("ui_results", {"total": 0, "passed": 0, "failed": 0, "healed": 0}),
            "S6": ("api_results", {"total": 0, "passed": 0, "failed": 0, "skipped": 0}),
            "S7": ("stability_results", {"forced": True, "reason": "空转超限"}),
            "S8": ("attack_chains", []),
            "S9": ("aggregated_result", {"forced": True, "reason": "空转超限"}),
            "S10": None,  # S10 是最后阶段，无法推进
        }
        entry = advance_map.get(current_stage)
        if entry is None:
            return
        attr_name, default_val = entry
        setattr(wd, attr_name, default_val)

    # ─────────────────────────────────────────
    # 阶段工具过滤
    # ─────────────────────────────────────────

    def get_stage_tools(self, current_stage: str) -> set:
        """获取当前阶段相关的工具集合（实例版）"""
        return self._get_stage_tools_static(current_stage)

    @staticmethod
    def _get_stage_tools_static(current_stage: str) -> set:
        """静态版：获取当前阶段相关的工具集合（供外部复用）"""
        stage_tool_map = STAGE_TOOL_MAP

        _EXCLUDED_TOOLS = {"ask_user", "analyze_error", "adjust_strategy", "summarize_progress"}

        idx = ALL_STAGES.index(current_stage) if current_stage in ALL_STAGES else 0
        result = set()
        # 当前阶段
        result.update(stage_tool_map.get(current_stage, set()))
        # 下一阶段（提前感知），排除非业务工具
        if idx < len(ALL_STAGES) - 1:
            next_tools = stage_tool_map.get(ALL_STAGES[idx + 1], set())
            result.update(next_tools - _EXCLUDED_TOOLS)

        return result

    # ─────────────────────────────────────────
    # 阶段完成处理
    # ─────────────────────────────────────────

    def on_stage_complete(self, ctx: AgentContext, stage: str) -> None:
        """阶段完成时的统一处理：事件通知 + 自动快照"""
        self._emit(EventType.STAGE_COMPLETE, stage=stage)
        self._auto_checkpoint(ctx, current_stage=stage)

    def _auto_checkpoint(self, ctx: AgentContext, current_stage: str = "") -> None:
        """自动保存快照（阶段完成时调用）"""
        if not self.checkpoint:
            return

        progress = ctx.get_progress_summary()
        self.checkpoint.save(
            task=ctx.task,
            working_data=ctx.working_data,
            steps=ctx.steps,
            completed_stages=progress["completed_stages"],
            current_stage=current_stage,
            total_tokens=ctx.total_tokens,
            duration_seconds=progress["elapsed_seconds"],
            mock_mode=ctx.working_data.mock_mode,
            config_path=ctx.working_data.config_path,
            errors=ctx.errors,
        )

    def _emit(self, event_type: EventType, **data) -> None:
        """发出事件的快捷方法"""
        if self.event_bus:
            self.event_bus.emit_simple(event_type, **data)

    # ─────────────────────────────────────────
    # 任务完成检测
    # ─────────────────────────────────────────

    def is_task_complete(self, content: str, ctx: AgentContext) -> bool:
        """判断任务是否完成"""
        completion_keywords = ["任务完成", "全部完成", "测试完毕", "报告已生成", "执行结束"]
        content_lower = content.lower()

        for kw in completion_keywords:
            if kw in content_lower:
                return True

        if ctx.working_data.report_files:
            return True

        return False

    # ─────────────────────────────────────────
    # 计划步骤管理
    # ─────────────────────────────────────────

    def update_plan_step(self, plan: Plan, tool_name: str, success: bool, summary: str) -> None:
        """更新计划步骤状态"""
        if self.planner is None:
            return
        for step in plan.steps:
            if step.tool == tool_name and step.status == "pending":
                step.status = "completed" if success else "failed"
                step.result_summary = summary[:100]
                self.planner.update_step(step.id, step.status, summary[:100])
                break

    def find_plan_step(self, plan: Plan, tool_name: str):
        """查找计划中的步骤"""
        for step in plan.steps:
            if step.tool == tool_name:
                return step
        return None
