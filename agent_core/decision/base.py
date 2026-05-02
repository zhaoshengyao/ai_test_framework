"""
决策提供者 抽象基类
====================
定义 Agent 推理决策的统一接口。

核心思路：
- Engine 只负责"工具执行 + 状态管理 + 流程控制"
- "下一步该做什么"的推理决策由 DecisionProvider 完成
- 三种 Provider 实现不同的驱动方式
"""

from __future__ import annotations

import json
import hashlib
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Optional, Callable


class DecisionMode(str, Enum):
    """决策模式"""
    EMBEDDED = "embedded"       # 内嵌 LLM
    EXTERNAL = "external"       # 外部 Agent
    HYBRID = "hybrid"           # 混合模式


@dataclass
class DecisionContext:
    """
    决策上下文
    
    每次决策时，Engine 把当前状态打包成 DecisionContext 交给 Provider。
    Provider 基于这些信息决定下一步行动。
    """
    # 任务信息
    task: str = ""
    step_count: int = 0
    max_steps: int = 40
    total_tokens: int = 0
    
    # 阶段进度
    current_stage: str = ""
    completed_stages: list[str] = field(default_factory=list)
    failed_stages: list[str] = field(default_factory=list)
    completed_steps_text: str = ""   # 已完成步骤的文字描述
    
    # 可用工具
    available_tools: list[dict] = field(default_factory=list)
    available_tools_text: str = ""
    
    # 上下文
    memory_context: str = ""
    plan_context: str = ""
    project_type: str = ""
    mock_mode: bool = False
    
    # 项目配置（v2.0.1 新增：让 Provider 知道配置信息）
    config_path: str = ""
    base_url: str = ""
    frontend_url: str = ""
    
    # 执行状态
    consecutive_errors: int = 0
    errors: list[str] = field(default_factory=list)
    
    # 原始消息（用于 LLM Provider）
    messages: list[dict] = field(default_factory=list)
    
    def to_prompt_text(self) -> str:
        """生成人类可读的上下文描述（用于外部 Agent）"""
        parts = [
            f"任务: {self.task}",
            f"当前步骤: {self.step_count}/{self.max_steps}",
            f"当前阶段: {self.current_stage or '未确定'}",
            f"已完成阶段: {', '.join(self.completed_stages) or '无'}",
        ]
        if self.failed_stages:
            parts.append(f"失败阶段: {', '.join(self.failed_stages)}")
        if self.consecutive_errors:
            parts.append(f"连续错误: {self.consecutive_errors}")
        if self.completed_steps_text:
            parts.append(f"已完成步骤:\n{self.completed_steps_text[:500]}")
        return "\n".join(parts)
    
    def to_dict(self) -> dict:
        """序列化为字典（用于 HTTP 传输）"""
        return {
            "task": self.task,
            "step_count": self.step_count,
            "max_steps": self.max_steps,
            "total_tokens": self.total_tokens,
            "current_stage": self.current_stage,
            "completed_stages": self.completed_stages,
            "failed_stages": self.failed_stages,
            "completed_steps_text": self.completed_steps_text[:1000],
            "available_tools": self.available_tools,
            "available_tools_text": self.available_tools_text[:2000],
            "memory_context": self.memory_context[:1000],
            "plan_context": self.plan_context[:1000],
            "project_type": self.project_type,
            "mock_mode": self.mock_mode,
            "consecutive_errors": self.consecutive_errors,
            "errors": self.errors[:5],
        }


@dataclass
class DecisionResult:
    """
    决策结果
    
    Provider 返回给 Engine 的决策：推理 + 行动
    """
    # LLM 推理内容（thought）
    thought: str = ""
    
    # 工具调用（0 个 = 纯推理，1+ 个 = 行动）
    tool_calls: list[dict] = field(default_factory=list)
    # tool_call 格式: {"name": "s1_parse_config", "arguments": {"config_path": "..."}}
    
    # 是否任务完成
    is_complete: bool = False
    
    # 是否需要用户输入
    needs_user_input: bool = False
    user_prompt: str = ""
    
    # 元数据
    tokens_used: int = 0
    duration_ms: int = 0
    provider_name: str = ""
    
    @property
    def has_tool_calls(self) -> bool:
        return len(self.tool_calls) > 0
    
    def to_dict(self) -> dict:
        return {
            "thought": self.thought,
            "tool_calls": self.tool_calls,
            "is_complete": self.is_complete,
            "needs_user_input": self.needs_user_input,
            "tokens_used": self.tokens_used,
            "provider_name": self.provider_name,
        }


@dataclass
class ConfirmationRequest:
    """
    确认请求（Hybrid 模式用）
    
    当混合模式遇到关键决策点时，向外部请求确认
    """
    decision_point: str = ""        # 决策点名称
    proposed_action: str = ""       # 提议的行动
    tool_name: str = ""             # 要调用的工具
    tool_args: dict = field(default_factory=dict)
    thought: str = ""               # 推理过程
    confidence: float = 0.0         # 置信度 0-1
    risks: list[str] = field(default_factory=list)
    
    def to_dict(self) -> dict:
        return {
            "decision_point": self.decision_point,
            "proposed_action": self.proposed_action,
            "tool_name": self.tool_name,
            "tool_args": self.tool_args,
            "thought": self.thought,
            "confidence": self.confidence,
            "risks": self.risks,
        }


@dataclass
class ConfirmationResponse:
    """确认响应"""
    approved: bool = True
    modified_args: dict = field(default_factory=dict)   # 修改后的参数
    override_tool: str = ""                              # 替换工具
    comment: str = ""                                    # 备注


class DecisionProvider(ABC):
    """
    决策提供者 抽象基类
    
    所有驱动方式都实现这个接口。
    Engine 在每个 ReAct 循环中调用 decide()，获取下一步行动。
    """
    
    def __init__(self):
        self._decision_count = 0
        self._total_tokens = 0
    
    @property
    @abstractmethod
    def mode(self) -> DecisionMode:
        """决策模式"""
        ...
    
    @property
    def decision_count(self) -> int:
        return self._decision_count
    
    @property
    def total_tokens(self) -> int:
        return self._total_tokens
    
    @abstractmethod
    def decide(self, context: DecisionContext) -> DecisionResult:
        """
        做出决策
        
        Args:
            context: 当前决策上下文
            
        Returns:
            DecisionResult: 推理结果 + 行动
        """
        ...
    
    @abstractmethod
    def confirm(self, request: ConfirmationRequest) -> ConfirmationResponse:
        """
        确认决策（Hybrid 模式用）
        
        Embedded/External 模式直接返回 approved=True
        Hybrid 模式需要外部确认
        """
        ...
    
    def on_observation(self, tool_name: str, observation: str, success: bool) -> None:
        """
        工具执行结果回调（可选覆盖）
        
        让 Provider 知道上一步的执行结果，用于调整后续策略
        """
        pass
    
    def on_error(self, error: str) -> None:
        """错误回调"""
        pass
    
    def reset(self) -> None:
        """重置状态"""
        self._decision_count = 0
        self._total_tokens = 0
    
    def get_stats(self) -> dict:
        """获取统计信息"""
        return {
            "mode": self.mode.value,
            "decisions_made": self._decision_count,
            "total_tokens": self._total_tokens,
        }
