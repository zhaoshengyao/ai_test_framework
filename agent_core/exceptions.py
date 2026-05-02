"""
自定义异常体系
=============

为 AI 测试框架提供结构化的异常层级，
替代散落在各处的字符串错误和裸 except Exception。

使用方式：
    from agent_core.exceptions import (
        FrameworkError, ToolError, ParameterError,
        DependencyError, LLMError, StageError,
    )

层级：
    FrameworkError
    ├── ToolError                    # 工具执行相关
    │   ├── ParameterError           # 参数校验失败
    │   └── DependencyNotReadyError  # 依赖注入缺失
    ├── LLMError                     # LLM 调用相关
    │   └── RateLimitError           # 429/限流
    └── StageError                   # 阶段执行相关
        └── StageSkipError           # 阶段被跳过（P0 快速失败）
"""


class FrameworkError(Exception):
    """框架基础异常

    所有自定义异常的基类。
    提供 tool_name 上下文，方便错误追踪和分类处理。
    """

    def __init__(self, message: str, *, tool_name: str = ""):
        self.tool_name = tool_name
        super().__init__(message)

    def __str__(self):
        if self.tool_name:
            return f"[{self.tool_name}] {super().__str__()}"
        return super().__str__()


# ===== 工具执行相关 =====

class ToolError(FrameworkError):
    """工具执行异常基类"""

    def __init__(self, message: str, *, tool_name: str = "", original_error: Exception = None):
        self.original_error = original_error
        super().__init__(message, tool_name=tool_name)


class ParameterError(ToolError):
    """参数校验失败

    用于 validate_params 返回错误、缺少必需参数、参数类型不匹配等场景。
    这是确定性错误，不应重试。
    """

    def __init__(self, message: str, *, tool_name: str = "", param_name: str = ""):
        self.param_name = param_name
        super().__init__(message, tool_name=tool_name)


class DependencyNotReadyError(ToolError):
    """依赖注入缺失

    WorkingData 中缺少工具所需的依赖字段。
    用于 dep_manager.check_readiness 返回 not ready 的场景。
    """

    def __init__(self, message: str, *, tool_name: str = "", missing_fields: list = None):
        self.missing_fields = missing_fields or []
        super().__init__(message, tool_name=tool_name)


# ===== LLM 调用相关 =====

class LLMError(FrameworkError):
    """LLM 调用异常基类"""


class RateLimitError(LLMError):
    """LLM 限流/429 错误

    当 API 返回 429 或明确限流信号时抛出。
    引擎应据此终止执行，避免无效等待。
    """


# ===== 阶段执行相关 =====

class StageError(FrameworkError):
    """阶段执行异常基类"""

    def __init__(self, message: str, *, stage: str = "", tool_name: str = ""):
        self.stage = stage
        super().__init__(message, tool_name=tool_name)


class StageSkipError(StageError):
    """阶段被 P0 快速失败机制跳过

    当同类错误连续出现 ≥3 次触发阶段跳过时使用。
    """
