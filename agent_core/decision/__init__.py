"""
决策提供者（Decision Provider）
================================
将 Agent 的"推理决策"与"工具执行"解耦。

三种驱动模式：
1. EmbeddedLLMProvider  — 内嵌 LLM 做决策（原有模式）
2. ExternalAgentProvider — 外部 Agent 驱动（HTTP API / Stdin-Stdout）
3. HybridProvider       — 内嵌 LLM + 关键决策点外部确认
"""

from .base import (
    DecisionProvider,
    DecisionResult,
    DecisionContext,
    DecisionMode,
    ConfirmationRequest,
    ConfirmationResponse,
)
from .embedded import EmbeddedLLMProvider
from .external import ExternalAgentProvider
from .hybrid import HybridProvider

__all__ = [
    "DecisionProvider",
    "DecisionResult",
    "DecisionContext",
    "DecisionMode",
    "ConfirmationRequest",
    "ConfirmationResponse",
    "EmbeddedLLMProvider",
    "ExternalAgentProvider",
    "HybridProvider",
]
