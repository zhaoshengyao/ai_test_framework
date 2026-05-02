"""
单元测试 - 自定义异常体系
=========================
覆盖 exceptions.py 的异常层级和功能
"""

import pytest
from agent_core.exceptions import (
    FrameworkError,
    ToolError,
    ParameterError,
    DependencyNotReadyError,
    LLMError,
    RateLimitError,
    StageError,
    StageSkipError,
)


class TestFrameworkError:
    """FrameworkError 基类测试"""

    def test_basic_message(self):
        err = FrameworkError("出错了")
        assert str(err) == "出错了"

    def test_with_tool_name(self):
        err = FrameworkError("出错了", tool_name="s1_parse_config")
        assert "[s1_parse_config]" in str(err)
        assert "出错了" in str(err)
        assert err.tool_name == "s1_parse_config"

    def test_without_tool_name(self):
        err = FrameworkError("出错了")
        assert err.tool_name == ""


class TestToolError:
    """ToolError 测试"""

    def test_inherits_framework_error(self):
        assert issubclass(ToolError, FrameworkError)

    def test_with_original_error(self):
        original = ValueError("原始异常")
        err = ToolError("工具失败", tool_name="s5_execute", original_error=original)
        assert err.original_error is original
        assert err.tool_name == "s5_execute"

    def test_without_original_error(self):
        err = ToolError("工具失败")
        assert err.original_error is None


class TestParameterError:
    """ParameterError 测试"""

    def test_inherits_tool_error(self):
        assert issubclass(ParameterError, ToolError)

    def test_with_param_name(self):
        err = ParameterError("参数错误", tool_name="s6_execute", param_name="api_cases")
        assert err.param_name == "api_cases"
        assert err.tool_name == "s6_execute"

    def test_is_deterministic_error(self):
        """ParameterError 是确定性错误，不应重试"""
        err = ParameterError("参数校验失败")
        assert isinstance(err, ToolError)  # 可被 ToolError 分支捕获


class TestDependencyNotReadyError:
    """DependencyNotReadyError 测试"""

    def test_inherits_tool_error(self):
        assert issubclass(DependencyNotReadyError, ToolError)

    def test_with_missing_fields(self):
        err = DependencyNotReadyError(
            "依赖未就绪",
            tool_name="s9_evaluate_quality",
            missing_fields=["aggregated_result", "weight_config"],
        )
        assert err.missing_fields == ["aggregated_result", "weight_config"]
        assert len(err.missing_fields) == 2

    def test_default_missing_fields(self):
        err = DependencyNotReadyError("依赖缺失")
        assert err.missing_fields == []


class TestLLMError:
    """LLMError 测试"""

    def test_inherits_framework_error(self):
        assert issubclass(LLMError, FrameworkError)


class TestRateLimitError:
    """RateLimitError 测试"""

    def test_inherits_llm_error(self):
        assert issubclass(RateLimitError, LLMError)

    def test_is_llm_error_catchable(self):
        """RateLimitError 应被 LLMError 分支捕获"""
        with pytest.raises(LLMError):
            raise RateLimitError("429 Too Many Requests")


class TestStageError:
    """StageError 测试"""

    def test_inherits_framework_error(self):
        assert issubclass(StageError, FrameworkError)

    def test_with_stage(self):
        err = StageError("阶段失败", stage="S7")
        assert err.stage == "S7"


class TestStageSkipError:
    """StageSkipError 测试"""

    def test_inherits_stage_error(self):
        assert issubclass(StageSkipError, StageError)

    def test_is_stage_error_catchable(self):
        with pytest.raises(StageError):
            raise StageSkipError("S7 阶段被跳过", stage="S7")


class TestExceptionHierarchy:
    """异常层级完整性测试"""

    def test_all_inherit_from_framework_error(self):
        for exc_cls in [ToolError, ParameterError, DependencyNotReadyError,
                        LLMError, RateLimitError, StageError, StageSkipError]:
            assert issubclass(exc_cls, FrameworkError), f"{exc_cls.__name__} 不继承 FrameworkError"

    def test_tool_error_hierarchy(self):
        assert issubclass(ParameterError, ToolError)
        assert issubclass(DependencyNotReadyError, ToolError)

    def test_llm_error_hierarchy(self):
        assert issubclass(RateLimitError, LLMError)

    def test_stage_error_hierarchy(self):
        assert issubclass(StageSkipError, StageError)
