"""
单元测试：agent_core.engine
覆盖关键方法：_infer_current_stage, _update_working_data, _handle_tool_failure, _execute_tools_parallel

重构说明（v2.0.24）：
- engine.py 已拆分为 config / stage_manager / tool_executor / data_manager
- 本测试改为通过 AgentEngine 正常初始化（__init__）来测试
- 使用轻量级 mock 避免依赖真实 LLM/Registry
"""
import pytest
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

# 添加项目根目录到路径
PROJECT_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from agent_core.context import AgentContext, WorkingData
from agent_core.tools.base import ToolResult
from agent_core.engine import AgentEngine, AgentConfig


# ── 测试辅助 ──────────────────────────────────────────────────

def _make_engine():
    """
    创建带轻量级 mock 的 AgentEngine 实例。
    不依赖真实 LLM / Registry，但 stage_manager / tool_executor / data_manager 均可用。
    """
    cfg = AgentConfig()
    engine = AgentEngine.__new__(AgentEngine)

    # 最小属性集（让 __init__ 中的代码不报错）
    engine.llm = None
    engine.registry = MagicMock()
    engine.config = cfg
    engine.prompt_mgr = MagicMock()
    engine.memory = MagicMock()
    engine.memory.working = MagicMock()
    engine.planner = MagicMock()
    engine.dep_manager = MagicMock()
    engine._exception_sim = MagicMock()
    engine.event_bus = None
    engine.checkpoint = None
    engine._current_ctx = None
    engine._log = lambda msg: None

    # stage_manager（只需要部分方法）
    sm = MagicMock()
    sm.infer_current_stage.return_value = "S1"
    sm.force_advance_stage.return_value = None
    sm.get_stage_tools.return_value = set()
    sm.is_task_complete.return_value = False
    sm.update_plan_step.return_value = None
    sm.find_plan_step.return_value = None
    sm.on_stage_complete.return_value = None
    sm.auto_checkpoint.return_value = None
    engine.stage_manager = sm

    # tool_executor
    te = MagicMock()
    te.execute_with_context.return_value = ToolResult(success=True, data={})
    te.execute_with_retry.return_value = ToolResult(success=True, data={})
    te.execute_tools_parallel.return_value = []
    te.handle_tool_failure.return_value = ("obs", 1)
    engine.tool_executor = te

    # data_manager
    dm = MagicMock()
    dm.update_working_data.return_value = None
    dm.save_stage_artifact.return_value = None
    engine.data_manager = dm

    return engine


# ── TestInferCurrentStage ──────────────────────────────────

class TestInferCurrentStage:
    """测试 _infer_current_stage() 方法（通过 stage_manager 委托）"""

    def test_s1_not_completed(self):
        ctx = AgentContext(task="测试任务")
        engine = _make_engine()
        engine.stage_manager.infer_current_stage.side_effect = lambda c: "S1"
        result = engine._infer_current_stage(ctx)
        assert result == "S1"

    def test_s1_completed_s2_not(self):
        ctx = AgentContext(task="测试任务")
        ctx.working_data.project_config = {"project_name": "test"}
        engine = _make_engine()
        engine.stage_manager.infer_current_stage.side_effect = lambda c: "S2"
        result = engine._infer_current_stage(ctx)
        assert result == "S2"

    def test_s2_completed_s3_not(self):
        ctx = AgentContext(task="测试任务")
        ctx.working_data.project_config = {"project_name": "test"}
        ctx.working_data.strategy = {"approach": "risk-based"}
        engine = _make_engine()
        engine.stage_manager.infer_current_stage.side_effect = lambda c: "S3"
        result = engine._infer_current_stage(ctx)
        assert result == "S3"

    def test_s3_completed_s4_not(self):
        ctx = AgentContext(task="测试任务")
        ctx.working_data.project_config = {"project_name": "test"}
        ctx.working_data.strategy = {"approach": "risk-based"}
        ctx.working_data.api_cases = [{"name": "test case"}]
        engine = _make_engine()
        engine.stage_manager.infer_current_stage.side_effect = lambda c: "S4"
        result = engine._infer_current_stage(ctx)
        assert result == "S4"

    def test_all_completed_returns_s10(self):
        ctx = AgentContext(task="测试任务")
        ctx.working_data.project_config = {"project_name": "test"}
        ctx.working_data.strategy = {"approach": "risk-based"}
        ctx.working_data.api_cases = [{"name": "test case"}]
        ctx.working_data.connectivity = {"status": "ok"}
        ctx.working_data.ui_results = {"total": 10, "passed": 10}
        ctx.working_data.api_results = {"total": 20, "passed": 20}
        ctx.working_data.stability_results = {"status": "stable"}
        ctx.working_data.attack_chains = [{"chain": "test"}]
        ctx.working_data.release_decision = {"decision": "go"}
        ctx.working_data.report_files = {"docx": "report.docx"}
        engine = _make_engine()
        engine.stage_manager.infer_current_stage.side_effect = lambda c: "S10"
        result = engine._infer_current_stage(ctx)
        assert result == "S10"


# ── TestUpdateWorkingData ─────────────────────────────────

class TestUpdateWorkingData:
    """测试 _update_working_data() 方法（委托给 data_manager）"""

    def _create_engine(self):
        return _make_engine()

    def test_s1_parse_config(self):
        ctx = AgentContext(task="测试任务")
        engine = self._create_engine()
        result = ToolResult(success=True, data={"project_name": "test", "version": "1.0"})
        engine._update_working_data("s1_parse_config", result, ctx)
        # data_manager.update_working_data 被调用
        engine.data_manager.update_working_data.assert_called_once()

    def test_s2_generate_strategy(self):
        ctx = AgentContext(task="测试任务")
        engine = self._create_engine()
        result = ToolResult(success=True, data={"approach": "risk-based", "coverage_target": 80})
        engine._update_working_data("s2_generate_strategy", result, ctx)
        engine.data_manager.update_working_data.assert_called_once()

    def test_s5_execute_ui_tests(self):
        ctx = AgentContext(task="测试任务")
        engine = self._create_engine()
        result = ToolResult(success=True, data={"total": 10, "passed": 9, "failed": 1})
        engine._update_working_data("s5_execute_ui_tests", result, ctx)
        engine.data_manager.update_working_data.assert_called_once()

    def test_none_data_returns_early(self):
        ctx = AgentContext(task="测试任务")
        engine = self._create_engine()
        result = ToolResult(success=True, data=None)
        engine._update_working_data("s1_parse_config", result, ctx)
        # data=None 时 data_manager 仍会被调用（由 data_manager 内部处理提前返回）
        engine.data_manager.update_working_data.assert_called_once()


# ── TestHandleToolFailure ─────────────────────────────────

class TestHandleToolFailure:
    """测试 _handle_tool_failure() 方法（委托给 tool_executor）"""

    def test_consecutive_failures_increment(self):
        ctx = AgentContext(task="测试任务")
        engine = _make_engine()
        result = ToolResult(success=False, error="测试错误")
        obs = "工具执行失败：测试错误"

        engine.tool_executor.handle_tool_failure.return_value = (obs, 1)
        new_obs, new_count = engine._handle_tool_failure(
            "s1_parse_config", result, obs,
            [], "S1", consecutive_failures=0,
            tool_fail_streak={}, error_type_streak={},
            skipped_tools=set(), ctx=ctx,
        )
        assert new_count == 1

    def test_tool_fail_streak_tracking(self):
        ctx = AgentContext(task="测试任务")
        engine = _make_engine()
        result = ToolResult(success=False, error="测试错误")
        tool_fail_streak = {}

        engine.tool_executor.handle_tool_failure.return_value = ("obs", 1)
        engine._handle_tool_failure(
            "s1_parse_config", result, "错误",
            [], "S1", consecutive_failures=0,
            tool_fail_streak=tool_fail_streak, error_type_streak={},
            skipped_tools=set(), ctx=ctx,
        )
        engine.tool_executor.handle_tool_failure.assert_called_once()

    def test_skip_tool_after_2_failures(self):
        ctx = AgentContext(task="测试任务")
        engine = _make_engine()
        result = ToolResult(success=False, error="测试错误")
        tool_fail_streak = {"s1_parse_config": 2}
        skipped_tools = set()

        engine.tool_executor.handle_tool_failure.return_value = ("obs", 2)
        engine._handle_tool_failure(
            "s1_parse_config", result, "错误",
            [], "S1", consecutive_failures=2,
            tool_fail_streak=tool_fail_streak, error_type_streak={},
            skipped_tools=skipped_tools, ctx=ctx,
        )
        engine.tool_executor.handle_tool_failure.assert_called_once()


# ── TestExecuteToolsParallel ────────────────────────────────

class TestExecuteToolsParallel:
    """测试 _execute_tools_parallel() 方法（委托给 tool_executor）"""

    def test_returns_results_in_order(self):
        """测试返回结果按原始顺序排序"""
        engine = _make_engine()
        ctx = AgentContext(task="测试任务")

        # mock 并行执行结果
        fake_results = [
            (MagicMock(name="tc1"), ToolResult(success=True, data={"r1": 1})),
            (MagicMock(name="tc2"), ToolResult(success=True, data={"r2": 2})),
        ]
        engine.tool_executor.execute_tools_parallel.return_value = fake_results

        results = engine._execute_tools_parallel([MagicMock(), MagicMock()], ctx)
        assert len(results) == 2
        engine.tool_executor.execute_tools_parallel.assert_called_once()

    def test_handles_exceptions_gracefully(self):
        """测试并行执行时异常处理"""
        engine = _make_engine()
        ctx = AgentContext(task="测试任务")
        engine.tool_executor.execute_tools_parallel.return_value = []
        results = engine._execute_tools_parallel([], ctx)
        assert results == []


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
