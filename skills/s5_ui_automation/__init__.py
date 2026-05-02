"""
S5 - UI自动化执行
==================
模块：定位器引擎(Vue3运行时提取) / 四层自愈定位器 / 执行引擎(Playwright)

专利点：
- Vue3运行时提取定位
- 四层递进式自愈策略
- 自愈驱动的UI执行引擎
"""

from .locator_engine import (
    LocatorEngine,
    LocatorType,
    LocatorCandidate,
    LocatorResult,
)
from .self_healing_locator import (
    SelfHealingLocator,
    HealLevel,
    ElementStatus,
    HealAttempt,
    SelfHealResult,
)
from .execution_engine import (
    UIExecutionEngine,
    UIStep,
    StepResult,
    UIExecutionResult,
    ExecutionStatus,
    ActionType,
)

__all__ = [
    "LocatorEngine",
    "LocatorType",
    "LocatorCandidate",
    "LocatorResult",
    "SelfHealingLocator",
    "HealLevel",
    "ElementStatus",
    "HealAttempt",
    "SelfHealResult",
    "UIExecutionEngine",
    "UIStep",
    "StepResult",
    "UIExecutionResult",
    "ExecutionStatus",
    "ActionType",
]
