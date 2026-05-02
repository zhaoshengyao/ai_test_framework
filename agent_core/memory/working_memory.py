"""
工作记忆
========
当前任务状态、中间结果、待办事项
增强版 WorkingData，支持结构化读写和快照
"""

import json
import time
from dataclasses import dataclass, field, asdict
from typing import Any, Optional

from .base import BaseMemory, MemoryEntry, MemoryType


@dataclass
class TaskTodo:
    """待办任务"""
    id: str
    description: str
    status: str = "pending"  # pending / in_progress / completed / skipped / failed
    assigned_tool: str = ""   # 预计使用的工具
    stage: str = ""           # 所属阶段 (S1-S10)
    priority: int = 0         # 优先级
    result_summary: str = ""  # 执行结果摘要
    timestamp: float = field(default_factory=time.time)


@dataclass
class StageState:
    """阶段状态"""
    name: str                 # S1-S10
    status: str = "pending"   # pending / running / completed / failed / skipped
    start_time: float = 0
    end_time: float = 0
    error: str = ""
    summary: str = ""
    
    @property
    def duration(self) -> float:
        if self.end_time and self.start_time:
            return round(self.end_time - self.start_time, 2)
        return 0


class WorkingMemory(BaseMemory):
    """
    工作记忆
    
    特点：
    - 存储当前任务的中间状态和结果
    - 待办列表管理（Agent 规划后的执行清单）
    - 阶段进度追踪
    - 快照功能（关键节点保存状态）
    - 与 Engine 的 WorkingData 联动
    """
    
    def __init__(self):
        self._entries: dict[str, MemoryEntry] = {}
        
        # 工作数据（S1-S10 中间结果）
        self.data: dict[str, Any] = {}
        
        # 待办列表
        self.todos: list[TaskTodo] = []
        
        # 阶段状态
        self.stages: dict[str, StageState] = {
            f"S{i}": StageState(name=f"S{i}") for i in range(1, 11)
        }
        
        # 快照
        self._snapshots: dict[str, dict] = {}
        
        # 当前阶段
        self.current_stage: str = ""
        self.current_todo_index: int = 0
    
    # ========== BaseMemory 接口实现 ==========
    
    def add(self, entry: MemoryEntry) -> str:
        if entry.timestamp == 0:
            entry.timestamp = time.time()
        self._entries[entry.id] = entry
        return entry.id
    
    def get(self, entry_id: str) -> Optional[MemoryEntry]:
        return self._entries.get(entry_id)
    
    def search(
        self,
        query: str = "",
        memory_type: MemoryType | None = None,
        tags: list[str] | None = None,
        source: str = "",
        min_importance: float = 0.0,
        limit: int = 10,
    ) -> list[MemoryEntry]:
        results = []
        for entry in self._entries.values():
            if min_importance > 0 and entry.importance < min_importance:
                continue
            if memory_type and entry.type != memory_type:
                continue
            if source and entry.source != source:
                continue
            if tags and not all(t in entry.tags for t in tags):
                continue
            if query and query.lower() not in entry.content.lower():
                continue
            results.append(entry)
            if len(results) >= limit:
                break
        return results
    
    def remove(self, entry_id: str) -> bool:
        if entry_id in self._entries:
            del self._entries[entry_id]
            return True
        return False
    
    def clear(self) -> int:
        count = len(self._entries)
        self._entries.clear()
        self.data.clear()
        self.todos.clear()
        for stage in self.stages.values():
            stage.status = "pending"
            stage.error = ""
            stage.summary = ""
        self._snapshots.clear()
        return count
    
    def count(self) -> int:
        return len(self._entries)
    
    # ========== 工作数据管理 ==========
    
    def set_data(self, key: str, value: Any, source: str = ""):
        """设置工作数据"""
        self.data[key] = value
        # 同时记录一条记忆
        entry = MemoryEntry(
            type=MemoryType.OBSERVATION,
            content=f"数据更新: {key}",
            source=source,
            importance=0.6,
            tags=["data_update", key],
        )
        self.add(entry)
    
    def get_data(self, key: str, default: Any = None) -> Any:
        """获取工作数据"""
        return self.data.get(key, default)
    
    def has_data(self, key: str) -> bool:
        """检查工作数据是否存在"""
        return key in self.data and self.data[key] is not None
    
    # ========== 待办列表管理 ==========
    
    def set_todos(self, todos: list[dict]):
        """设置待办列表（从 Planner 的计划转换）"""
        self.todos = []
        for i, td in enumerate(todos):
            self.todos.append(TaskTodo(
                id=td.get("id", f"todo_{i}"),
                description=td.get("description", ""),
                status=td.get("status", "pending"),
                assigned_tool=td.get("tool", ""),
                stage=td.get("stage", ""),
                priority=td.get("priority", i),
            ))
        self.current_todo_index = 0
    
    def get_next_todo(self) -> Optional[TaskTodo]:
        """获取下一个待办"""
        for todo in self.todos:
            if todo.status == "pending":
                return todo
        return None
    
    def update_todo(self, todo_id: str, status: str, result_summary: str = ""):
        """更新待办状态"""
        for todo in self.todos:
            if todo.id == todo_id:
                todo.status = status
                todo.result_summary = result_summary
                todo.timestamp = time.time()
                break
    
    def get_todo_progress(self) -> dict:
        """获取待办进度"""
        total = len(self.todos)
        completed = sum(1 for t in self.todos if t.status == "completed")
        failed = sum(1 for t in self.todos if t.status == "failed")
        skipped = sum(1 for t in self.todos if t.status == "skipped")
        pending = sum(1 for t in self.todos if t.status == "pending")
        
        return {
            "total": total,
            "completed": completed,
            "failed": failed,
            "skipped": skipped,
            "pending": pending,
            "progress": f"{completed}/{total}" if total > 0 else "0/0",
            "completion_rate": completed / total if total > 0 else 0,
        }
    
    # ========== 阶段状态管理 ==========
    
    def update_stage(self, stage_name: str, status: str, error: str = "", summary: str = ""):
        """更新阶段状态"""
        if stage_name not in self.stages:
            self.stages[stage_name] = StageState(name=stage_name)
        
        stage = self.stages[stage_name]
        stage.status = status
        
        if status == "running":
            stage.start_time = time.time()
            self.current_stage = stage_name
        elif status in ("completed", "failed", "skipped"):
            stage.end_time = time.time()
        
        if error:
            stage.error = error
        if summary:
            stage.summary = summary
    
    def get_completed_stages(self) -> list[str]:
        """获取已完成的阶段列表"""
        return [name for name, stage in self.stages.items() if stage.status == "completed"]
    
    def get_failed_stages(self) -> list[str]:
        """获取失败的阶段列表"""
        return [name for name, stage in self.stages.items() if stage.status == "failed"]
    
    def get_stage_progress_text(self) -> str:
        """获取阶段进度文本（用于 Prompt）"""
        parts = []
        for name in ["S1", "S2", "S3", "S4", "S5", "S6", "S7", "S8", "S9", "S10"]:
            stage = self.stages.get(name)
            if not stage:
                continue
            
            status_map = {
                "pending": "[ ]",
                "running": "[>]",
                "completed": "[OK]",
                "failed": "[!!]",
                "skipped": "[--]",
            }
            icon = status_map.get(stage.status, "[?]")
            line = f"{icon} {name}"
            if stage.summary:
                line += f": {stage.summary[:50]}"
            if stage.error:
                line += f" (错误: {stage.error[:30]})"
            parts.append(line)
        
        return "\n".join(parts)
    
    # ========== 快照 ==========
    
    def save_snapshot(self, name: str) -> str:
        """保存当前状态快照"""
        snapshot = {
            "data_keys": list(self.data.keys()),
            "todos": [
                {"id": t.id, "description": t.description, "status": t.status}
                for t in self.todos
            ],
            "stages": {
                name: {"status": s.status, "summary": s.summary}
                for name, s in self.stages.items()
            },
            "current_stage": self.current_stage,
            "timestamp": time.time(),
        }
        self._snapshots[name] = snapshot
        return name
    
    def get_snapshot(self, name: str) -> Optional[dict]:
        """获取快照"""
        return self._snapshots.get(name)
    
    # ========== Prompt 生成 ==========
    
    def get_status_for_prompt(self) -> str:
        """获取当前状态文本（用于注入 Prompt）"""
        parts = []
        
        # 当前阶段
        if self.current_stage:
            parts.append(f"当前阶段: {self.current_stage}")
        
        # 阶段进度
        parts.append("\n阶段进度:")
        parts.append(self.get_stage_progress_text())
        
        # 待办进度
        progress = self.get_todo_progress()
        parts.append(f"\n待办进度: {progress['progress']} (完成率: {progress['completion_rate']:.0%})")
        
        # 待办详情
        pending_todos = [t for t in self.todos if t.status == "pending"]
        if pending_todos:
            parts.append("待执行:")
            for t in pending_todos[:5]:
                tool_hint = f" [{t.assigned_tool}]" if t.assigned_tool else ""
                parts.append(f"  - {t.description}{tool_hint}")
        
        # 工作数据摘要
        if self.data:
            parts.append(f"\n已有数据: {', '.join(self.data.keys())}")
        
        return "\n".join(parts)
    
    def get_summary(self) -> dict:
        """获取工作记忆摘要"""
        return {
            "data_keys": list(self.data.keys()),
            "todos": self.get_todo_progress(),
            "stages": {
                name: {"status": s.status, "duration": s.duration}
                for name, s in self.stages.items()
            },
            "current_stage": self.current_stage,
            "snapshots": list(self._snapshots.keys()),
            "memory_entries": len(self._entries),
        }
