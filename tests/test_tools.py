"""
单元测试 - Tool 基础框架
=======================
覆盖 BaseTool、ToolResult、ToolRegistry 的核心逻辑
"""

import pytest
from unittest.mock import MagicMock, patch

from agent_core.tools.base import BaseTool, ToolResult
from agent_core.tools.registry import ToolRegistry


# ==================== ToolResult 测试 ====================

class TestToolResult:
    """ToolResult 数据类测试"""

    def test_success_result(self):
        result = ToolResult(success=True, data={"key": "value"}, summary="测试完成")
        assert result.success is True
        assert result.data == {"key": "value"}
        assert result.summary == "测试完成"
        assert result.error == ""

    def test_failure_result(self):
        result = ToolResult(success=False, error="连接超时")
        assert result.success is False
        assert result.error == "连接超时"
        assert result.data is None

    def test_to_observation_success(self):
        result = ToolResult(success=True, summary="配置解析完成", data={"name": "test"})
        obs = result.to_observation()
        assert "[OK]" in obs
        assert "配置解析完成" in obs
        assert "name" in obs

    def test_to_observation_failure(self):
        result = ToolResult(success=False, error="参数校验失败: 缺少 name")
        obs = result.to_observation()
        assert "[FAIL]" in obs
        assert "参数校验失败" in obs

    def test_to_observation_truncates_long_data(self):
        """大数据应截断到 300 字符"""
        long_data = "x" * 500
        result = ToolResult(success=True, data=long_data)
        obs = result.to_observation()
        assert "..." in obs
        assert len(obs) < 400  # 截断 + 前缀

    def test_to_observation_truncates_long_error(self):
        """长错误信息应截断到 200 字符"""
        long_error = "E" * 500
        result = ToolResult(success=False, error=long_error)
        obs = result.to_observation()
        assert "..." in obs


# ==================== BaseTool 测试 ====================

class DummyTool(BaseTool):
    """测试用工具"""
    name = "dummy_tool"
    description = "测试工具"
    parameters = {
        "type": "object",
        "properties": {
            "input_text": {"type": "string", "description": "输入文本"},
        },
        "required": ["input_text"],
    }

    def execute(self, **kwargs) -> ToolResult:
        return ToolResult(
            success=True,
            data={"output": kwargs.get("input_text", "").upper()},
            summary="执行完成",
        )


class TestBaseTool:
    """BaseTool 抽象类测试"""

    def test_tool_requires_name(self):
        with pytest.raises(AssertionError):
            class NoName(BaseTool):
                parameters = {}
                def execute(self, **kwargs): pass
            NoName()  # 实例化时 __init__ 才会 assert

    def test_tool_requires_description(self):
        with pytest.raises(AssertionError):
            class NoDesc(BaseTool):
                name = "test"
                parameters = {}
                def execute(self, **kwargs): pass
            NoDesc()  # 实例化时 __init__ 才会 assert

    def test_validate_params_required_present(self):
        tool = DummyTool()
        assert tool.validate_params(input_text="hello") is None

    def test_validate_params_required_missing(self):
        tool = DummyTool()
        err = tool.validate_params()
        assert "input_text" in err

    def test_validate_params_allows_extra_params(self):
        """依赖注入的额外参数不应被拒绝"""
        tool = DummyTool()
        assert tool.validate_params(input_text="hello", injected_param="val") is None

    def test_to_openai_function_format(self):
        tool = DummyTool()
        func = tool.to_openai_function()
        assert func["type"] == "function"
        assert func["function"]["name"] == "dummy_tool"
        assert "input_text" in func["function"]["parameters"]["properties"]


# ==================== ToolRegistry 测试 ====================

class TestToolRegistry:
    """ToolRegistry 测试"""

    def test_register_and_get(self):
        reg = ToolRegistry()
        tool = DummyTool()
        reg.register(tool)
        assert reg.get("dummy_tool") is tool

    def test_register_duplicate_raises(self):
        reg = ToolRegistry()
        reg.register(DummyTool())
        with pytest.raises(ValueError):
            reg.register(DummyTool())

    def test_get_unknown_returns_none(self):
        reg = ToolRegistry()
        assert reg.get("nonexistent") is None

    def test_list_tools(self):
        reg = ToolRegistry()
        reg.register(DummyTool())
        assert "dummy_tool" in reg.list_tools()

    def test_get_all_functions(self):
        reg = ToolRegistry()
        reg.register(DummyTool())
        funcs = reg.get_all_functions()
        assert len(funcs) == 1
        assert funcs[0]["type"] == "function"
        assert funcs[0]["function"]["name"] == "dummy_tool"

    def test_execute_success(self):
        reg = ToolRegistry()
        reg.register(DummyTool())
        result = reg.execute("dummy_tool", input_text="hello")
        assert result.success is True
        assert result.data["output"] == "HELLO"

    def test_execute_unknown_tool(self):
        reg = ToolRegistry()
        result = reg.execute("nonexistent")
        assert result.success is False
        assert "未知工具" in result.error

    def test_execute_missing_required_param(self):
        reg = ToolRegistry()
        reg.register(DummyTool())
        result = reg.execute("dummy_tool")
        assert result.success is False
        assert "input_text" in result.error

    def test_register_batch(self):
        reg = ToolRegistry()
        tools = [DummyTool(), DummyTool()]
        count = reg.register_batch(tools)
        assert count == 1  # 第二个重复被跳过

    def test_len(self):
        reg = ToolRegistry()
        reg.register(DummyTool())
        assert len(reg) == 1
