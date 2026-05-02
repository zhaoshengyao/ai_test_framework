"""
单元测试 - 上下文管理
=====================
覆盖 AgentContext、WorkingData、StepRecord 的核心逻辑
"""

import pytest
from agent_core.context import AgentContext, WorkingData, StepRecord


class TestWorkingData:
    """WorkingData 数据容器测试"""

    def test_default_values(self):
        wd = WorkingData()
        assert wd.project_config is None
        assert wd.requirements == []
        assert wd.strategy is None
        assert wd.report_files == {}
        assert wd.mock_mode is False

    def test_custom_values(self):
        wd = WorkingData(config_path="/test/config.yaml", mock_mode=True)
        assert wd.config_path == "/test/config.yaml"
        assert wd.mock_mode is True

    def test_get_stage_data(self):
        wd = WorkingData()
        wd.project_config = {"name": "test"}
        wd.requirements = [{"id": "R1"}]
        data = wd.get_stage_data("s1")
        assert "project_config" in data
        assert "requirements" in data
        assert "strategy" not in data  # S2 字段不应出现在 S1 数据中

    def test_get_stage_data_empty_stage(self):
        wd = WorkingData()
        data = wd.get_stage_data("s99")
        assert data == {}

    def test_is_stage_completed(self):
        wd = WorkingData()
        assert wd.is_stage_completed("s1") is False
        wd.project_config = {"name": "test"}
        assert wd.is_stage_completed("s1") is True

    def test_is_stage_completed_empty_list(self):
        wd = WorkingData()
        wd.requirements = []
        assert wd.is_stage_completed("s1") is False  # 空 list 不算完成

    def test_is_stage_completed_empty_dict(self):
        wd = WorkingData()
        wd.report_files = {}
        assert wd.is_stage_completed("s10") is False  # 空 dict 不算完成


class TestStepRecord:
    """StepRecord 测试"""

    def test_basic_step(self):
        step = StepRecord(step=1, thought="分析配置", action="s1_parse_config", observation="配置解析完成")
        assert step.step == 1
        assert step.action == "s1_parse_config"

    def test_to_message_pair_with_action(self):
        step = StepRecord(step=1, thought="调用工具", action="s1_parse_config", action_input={"config_path": "/test.yaml"}, observation="[OK] 配置解析完成")
        msgs = step.to_message_pair()
        assert len(msgs) == 2  # assistant + tool
        assert msgs[0]["role"] == "assistant"
        assert "tool_calls" in msgs[0]
        assert msgs[1]["role"] == "tool"

    def test_to_message_pair_without_action(self):
        step = StepRecord(step=2, thought="纯推理")
        msgs = step.to_message_pair()
        assert len(msgs) == 1  # 只有 assistant
        assert "tool_calls" not in msgs[0]

    def test_to_message_pair_compressed(self):
        step = StepRecord(step=3, thought="X" * 300, action="s1_parse_config", action_input={}, observation="Y" * 500)
        msgs = step.to_message_pair_compressed(obs_limit=200, thought_limit=100)
        assert len(msgs) == 2
        # thought 应被截断
        assert len(msgs[0]["content"]) <= 103  # 100 + "..."
        # observation 应被截断
        assert len(msgs[1]["content"]) <= 203  # 200 + "..."


class TestAgentContext:
    """AgentContext 测试"""

    def test_initial_state(self):
        ctx = AgentContext(task="测试任务")
        assert ctx.task == "测试任务"
        assert len(ctx.steps) == 0
        assert ctx.total_tokens == 0
        assert len(ctx.errors) == 0

    def test_add_step(self):
        ctx = AgentContext(task="测试任务")
        step = StepRecord(step=1, thought="思考", action="s1_parse_config")
        ctx.add_step(step)
        assert len(ctx.steps) == 1
        assert step.timestamp > 0  # 应被自动设置

    def test_get_progress_summary(self):
        ctx = AgentContext(task="测试任务")
        summary = ctx.get_progress_summary()
        assert "total_steps" in summary
        assert "completed_stages" in summary
        assert summary["total_steps"] == 0
