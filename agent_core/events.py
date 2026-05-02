"""
事件系统
========
Engine → CLI 的流式通信机制

设计思路：
1. Engine 在执行关键节点发出事件
2. CLI（或其他监听器）订阅事件并实时展示
3. 事件类型：步骤开始/完成/失败、阶段转换、LLM推理、进度更新
4. 支持多监听器（CLI + 日志 + WebSocket 等）
"""

import time
import logging
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Optional, Callable


class EventType(str, Enum):
    """事件类型"""
    # 引擎生命周期
    ENGINE_START = "engine_start"
    ENGINE_END = "engine_end"
    
    # 规划
    PLAN_CREATED = "plan_created"
    PLAN_UPDATED = "plan_updated"
    PLAN_REPLANNED = "plan_replanned"
    
    # 步骤
    STEP_START = "step_start"
    STEP_THOUGHT = "step_thought"       # LLM 推理结果
    STEP_ACTION = "step_action"         # 工具调用
    STEP_OBSERVATION = "step_observation"  # 工具结果
    STEP_COMPLETE = "step_complete"
    STEP_FAILED = "step_failed"
    STEP_SKIPPED = "step_skipped"
    
    # 阶段
    STAGE_START = "stage_start"
    STAGE_COMPLETE = "stage_complete"
    STAGE_FAILED = "stage_failed"
    STAGE_SKIPPED = "stage_skipped"
    
    # 进度
    PROGRESS_UPDATE = "progress_update"
    TOKEN_UPDATE = "token_update"
    
    # P5: LLM 流式
    LLM_STREAM = "llm_stream"           # 流式 chunk
    
    # 依赖
    DEPENDENCY_INJECTED = "dependency_injected"
    DEPENDENCY_MISSING = "dependency_missing"
    
    # 用户交互
    USER_QUESTION = "user_question"
    USER_RESPONSE = "user_response"
    
    # 报告
    REPORT_GENERATED = "report_generated"


@dataclass
class AgentEvent:
    """Agent 事件"""
    type: EventType
    data: dict = field(default_factory=dict)
    timestamp: float = 0
    source: str = "engine"
    
    def __post_init__(self):
        if self.timestamp == 0:
            self.timestamp = time.time()
    
    def to_dict(self) -> dict:
        return {
            "type": self.type.value,
            "data": self.data,
            "timestamp": self.timestamp,
            "source": self.source,
        }


# 监听器类型：接收 AgentEvent 的回调
EventListener = Callable[[AgentEvent], None]


class EventBus:
    """
    事件总线
    
    发布-订阅模式，支持多个监听器同时订阅
    """
    
    def __init__(self):
        self._listeners: dict[str, list[EventListener]] = {}
        self._global_listeners: list[EventListener] = []
        self._history: list[AgentEvent] = []
        self._max_history = 1000
    
    def subscribe(self, event_type: EventType, listener: EventListener) -> None:
        """订阅特定类型的事件"""
        self._listeners.setdefault(event_type.value, []).append(listener)
    
    def subscribe_all(self, listener: EventListener) -> None:
        """订阅所有事件"""
        self._global_listeners.append(listener)
    
    def unsubscribe(self, event_type: EventType, listener: EventListener) -> None:
        """取消订阅"""
        listeners = self._listeners.get(event_type.value, [])
        if listener in listeners:
            listeners.remove(listener)
    
    def emit(self, event: AgentEvent) -> None:
        """发出事件"""
        # 记录历史
        self._history.append(event)
        if len(self._history) > self._max_history:
            self._history = self._history[-self._max_history:]
        
        # 通知特定类型监听器
        for listener in self._listeners.get(event.type.value, []):
            try:
                listener(event)
            except Exception as e:
                logging.getLogger(__name__).warning(f"事件监听器异常: {e}")
        
        # 通知全局监听器
        for listener in self._global_listeners:
            try:
                listener(event)
            except Exception as e:
                logging.getLogger(__name__).warning(f"全局监听器异常: {e}")
    
    def emit_simple(self, event_type: EventType, **data) -> None:
        """快捷发出事件"""
        self.emit(AgentEvent(type=event_type, data=data))
    
    def get_history(self, event_type: EventType | None = None) -> list[AgentEvent]:
        """获取事件历史"""
        if event_type is None:
            return list(self._history)
        return [e for e in self._history if e.type == event_type]
    
    def clear_history(self) -> None:
        """清除历史"""
        self._history.clear()


class CLIEventListener:
    """
    CLI 事件监听器
    
    将事件转换为终端输出，支持实时进度展示
    """
    
    # 事件类型 → 展示模板
    TEMPLATES = {
        EventType.ENGINE_START: "[START] {message}",
        EventType.ENGINE_END: "[END] {message}",
        EventType.PLAN_CREATED: "[PLAN] 计划生成: {total_steps}步, 策略: {strategy}",
        EventType.PLAN_REPLANNED: "[REPLAN] 重新规划: {reason}",
        EventType.STEP_START: "[...] 步骤 {step_num}: 开始...",
        EventType.STEP_THOUGHT: "[THINK] {thought}",
        EventType.STEP_ACTION: "[TOOL] 调用工具: {tool_name}({args})",
        EventType.STEP_OBSERVATION: "[OBS] {result}",
        EventType.STEP_COMPLETE: "[OK] 步骤 {step_num}: 完成",
        EventType.STEP_FAILED: "[FAIL] 步骤 {step_num}: 失败 - {error}",
        EventType.STEP_SKIPPED: "[SKIP] 步骤 {step_num}: 跳过",
        EventType.STAGE_START: "--- 阶段 {stage} 开始 ---",
        EventType.STAGE_COMPLETE: "--- 阶段 {stage} 完成 ---",
        EventType.STAGE_FAILED: "--- 阶段 {stage} 失败 ---",
        EventType.DEPENDENCY_INJECTED: "[INJ] 依赖注入: {param} <- {source}",
        EventType.DEPENDENCY_MISSING: "[WARN] 依赖缺失: {param}",
        EventType.REPORT_GENERATED: "[REPORT] 报告生成: {format} -> {path}",
        EventType.PROGRESS_UPDATE: "[PROG] 进度: {completed}/{total} 阶段完成 ({percent}%)",
        EventType.TOKEN_UPDATE: "[TOKEN] Token: {used}/{budget}",
    }
    
    def __init__(self, verbose: bool = True, color: bool = True):
        self.verbose = verbose
        self.color = color
    
    def __call__(self, event: AgentEvent) -> None:
        """处理事件"""
        if not self.verbose:
            # 非 verbose 模式只显示关键事件
            key_events = {
                EventType.ENGINE_START, EventType.ENGINE_END,
                EventType.STAGE_START, EventType.STAGE_COMPLETE, EventType.STAGE_FAILED,
                EventType.STEP_FAILED, EventType.REPORT_GENERATED,
            }
            if event.type not in key_events:
                return
        
        template = self.TEMPLATES.get(event.type)
        if template:
            try:
                msg = template.format(**event.data)
                print(msg)
            except KeyError:
                # 模板中的键不在数据中，降级输出
                print(f"[{event.type.value}] {event.data}")
    
    @classmethod
    def attach(cls, engine, verbose: bool = True) -> 'CLIEventListener':
        """将 CLI 监听器挂载到 Engine"""
        listener = cls(verbose=verbose)
        if hasattr(engine, 'event_bus') and engine.event_bus:
            engine.event_bus.subscribe_all(listener)
        return listener


class LoggingEventListener:
    """日志事件监听器——将事件写入 logging"""
    
    def __init__(self, logger_name: str = "agent.events"):
        self.logger = logging.getLogger(logger_name)
    
    def __call__(self, event: AgentEvent) -> None:
        level = logging.DEBUG
        if event.type in (EventType.STEP_FAILED, EventType.STAGE_FAILED):
            level = logging.WARNING
        elif event.type in (EventType.ENGINE_START, EventType.ENGINE_END):
            level = logging.INFO
        
        self.logger.log(level, f"[{event.type.value}] {event.data}")
