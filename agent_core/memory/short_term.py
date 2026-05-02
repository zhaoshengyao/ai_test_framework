"""
短期记忆
========
对话历史 + 最近N步记录，窗口滑动，自动遗忘低重要性条目
"""

import time
from collections import deque
from typing import Optional

from .base import BaseMemory, MemoryEntry, MemoryType


class ShortTermMemory(BaseMemory):
    """
    短期记忆
    
    特点：
    - 固定容量，FIFO 淘汰
    - 支持按重要性加权保留
    - 对话上下文窗口管理
    - 快速检索最近执行记录
    """
    
    def __init__(self, max_entries: int = 100, max_conversation_turns: int = 20):
        self.max_entries = max_entries
        self.max_conversation_turns = max_conversation_turns
        self._entries: deque[MemoryEntry] = deque(maxlen=max_entries)
        self._conversation_turns: deque[MemoryEntry] = deque(maxlen=max_conversation_turns)
    
    def add(self, entry: MemoryEntry) -> str:
        """添加短期记忆"""
        if entry.timestamp == 0:
            entry.timestamp = time.time()
        
        self._entries.append(entry)
        
        # 对话类型单独追踪
        if entry.type in (MemoryType.CONVERSATION, MemoryType.DECISION):
            self._conversation_turns.append(entry)
        
        return entry.id
    
    def add_conversation(self, role: str, content: str, source: str = "") -> str:
        """快捷添加对话记录"""
        entry = MemoryEntry(
            type=MemoryType.CONVERSATION,
            content=f"{role}: {content}",
            source=source,
            tags=["conversation", role],
        )
        return self.add(entry)
    
    def add_observation(self, tool_name: str, result_summary: str, success: bool = True) -> str:
        """快捷添加工具观察"""
        entry = MemoryEntry(
            type=MemoryType.OBSERVATION,
            content=result_summary,
            source=tool_name,
            importance=0.8 if success else 0.9,
            tags=["observation", "success" if success else "failure", tool_name],
        )
        return self.add(entry)
    
    def add_error(self, source: str, error_msg: str, tool_name: str = "") -> str:
        """快捷添加错误记录"""
        entry = MemoryEntry(
            type=MemoryType.ERROR,
            content=error_msg,
            source=source or tool_name,
            importance=0.9,
            tags=["error", source, tool_name],
        )
        return self.add(entry)
    
    def get(self, entry_id: str) -> Optional[MemoryEntry]:
        for entry in self._entries:
            if entry.id == entry_id:
                return entry
        return None
    
    def search(
        self,
        query: str = "",
        memory_type: MemoryType | None = None,
        tags: list[str] | None = None,
        source: str = "",
        min_importance: float = 0.0,
        limit: int = 10,
    ) -> list[MemoryEntry]:
        """搜索短期记忆（倒序，最新的优先）"""
        results = []
        for entry in reversed(self._entries):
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
    
    def get_recent_observations(self, limit: int = 10) -> list[MemoryEntry]:
        """获取最近的观察记录"""
        return self.search(memory_type=MemoryType.OBSERVATION, limit=limit)
    
    def get_recent_errors(self, limit: int = 5) -> list[MemoryEntry]:
        """获取最近的错误"""
        return self.search(memory_type=MemoryType.ERROR, limit=limit)
    
    def get_conversation_context(self) -> list[MemoryEntry]:
        """获取对话上下文"""
        return list(self._conversation_turns)
    
    def get_conversation_text(self) -> str:
        """获取对话上下文文本（用于 Prompt 注入）"""
        if not self._conversation_turns:
            return ""
        return "\n".join(entry.content for entry in self._conversation_turns)
    
    def remove(self, entry_id: str) -> bool:
        """短期记忆不支持单独删除（FIFO自动淘汰）"""
        return False
    
    def clear(self) -> int:
        count = len(self._entries)
        self._entries.clear()
        self._conversation_turns.clear()
        return count
    
    def count(self) -> int:
        return len(self._entries)
    
    def get_summary(self) -> dict:
        """获取短期记忆摘要"""
        type_counts = {}
        for entry in self._entries:
            t = entry.type.value
            type_counts[t] = type_counts.get(t, 0) + 1
        
        return {
            "total": len(self._entries),
            "capacity": self.max_entries,
            "conversation_turns": len(self._conversation_turns),
            "type_counts": type_counts,
        }
