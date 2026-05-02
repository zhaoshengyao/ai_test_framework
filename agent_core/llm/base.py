"""
LLM 抽象基类
=============
定义统一的 LLM 调用接口
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Optional
from enum import Enum


class FinishReason(str, Enum):
    """LLM 响应结束原因"""
    STOP = "stop"
    TOOL_CALL = "tool_calls"
    LENGTH = "length"
    ERROR = "error"


@dataclass
class ToolCallInfo:
    """LLM 发起的工具调用"""
    id: str
    name: str
    arguments: dict  # 已解析的参数


@dataclass
class LLMResponse:
    """LLM 响应"""
    content: str = ""  # 文本回复
    tool_calls: list[ToolCallInfo] = field(default_factory=list)  # 工具调用
    finish_reason: FinishReason = FinishReason.STOP
    usage: dict = field(default_factory=dict)  # token 用量
    raw: Any = None  # 原始响应（调试用）
    
    @property
    def has_tool_calls(self) -> bool:
        return len(self.tool_calls) > 0
    
    @property
    def total_tokens(self) -> int:
        return self.usage.get("total_tokens", 0)


@dataclass
class LLMConfig:
    """LLM 配置"""
    provider: str = "openai"  # openai / deepseek / qwen / ollama
    model: str = "gpt-4o"
    api_key: str = ""
    base_url: str = ""  # 兼容 OpenAI 格式的 API 地址
    temperature: float = 0.3
    max_tokens: int = 4096
    timeout: int = 120  # 秒
    
    # 常用预设
    @classmethod
    def deepseek(cls, api_key: str, model: str = "deepseek-chat") -> "LLMConfig":
        return cls(
            provider="deepseek",
            model=model,
            api_key=api_key,
            base_url="https://api.deepseek.com/v1",
        )
    
    @classmethod
    def glm(cls, api_key: str, model: str = "glm-4-flash") -> "LLMConfig":
        return cls(
            provider="zhipu",
            model=model,
            api_key=api_key,
            base_url="https://open.bigmodel.cn/api/paas/v4",
        )
    
    @classmethod
    def qwen(cls, api_key: str, model: str = "qwen-plus") -> "LLMConfig":
        return cls(
            provider="qwen",
            model=model,
            api_key=api_key,
            base_url="https://dashscope.aliyuncs.com/compatible-mode/v1",
        )
    
    @classmethod
    def ollama(cls, model: str = "qwen2.5:7b", base_url: str = "http://localhost:11434") -> "LLMConfig":
        return cls(
            provider="ollama",
            model=model,
            base_url=f"{base_url}/v1",
        )


class BaseLLM(ABC):
    """LLM 抽象基类"""
    
    def __init__(self, config: LLMConfig):
        self.config = config
    
    @abstractmethod
    def chat(
        self,
        messages: list[dict],
        tools: list[dict] | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> LLMResponse:
        """
        调用 LLM
        
        Args:
            messages: 对话消息列表 [{"role": "system/user/assistant/tool", "content": "..."}]
            tools: OpenAI Function Calling 格式的工具列表
            temperature: 温度参数（覆盖默认值）
            max_tokens: 最大 token 数（覆盖默认值）
            
        Returns:
            LLMResponse
        """
        ...
    
    def chat_stream(
        self,
        messages: list[dict],
        tools: list[dict] | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
        on_chunk: 'Callable' = None,
    ) -> LLMResponse:
        """
        流式调用 LLM（P5 新增，可选覆盖）
        
        默认降级为同步 chat()，子类可覆盖实现真正的流式。
        """
        return self.chat(messages, tools, temperature, max_tokens)
    
    @abstractmethod
    def test_connection(self) -> bool:
        """测试连接是否正常"""
        ...
