"""
Master Agent 包（从 agent.py 拆分）
向后兼容：支持 from agent_core.master import MasterAgent
"""

from .data_models import StageStatus, StageResult, PipelineData
from .stage_runner import MasterAgent

__all__ = [
    "StageStatus",
    "StageResult",
    "PipelineData",
    "MasterAgent",
]
