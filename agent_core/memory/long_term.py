"""
长期记忆
========
跨会话持久化，项目经验、错误模式、成功策略
支持 JSON 文件持久化和关键词检索
"""

import json
import time
from pathlib import Path
from typing import Optional

from .base import BaseMemory, MemoryEntry, MemoryType


class LongTermMemory(BaseMemory):
    """
    长期记忆
    
    特点：
    - JSON 文件持久化
    - 跨会话保留
    - 按重要性衰减（可选）
    - 支持经验复用（相似项目/相似错误）
    """
    
    def __init__(self, storage_path: str = ""):
        self.storage_path = Path(storage_path) if storage_path else Path.home() / ".ai_test_agent" / "memory"
        self._entries: dict[str, MemoryEntry] = {}
        self._dirty = False  # 是否有未持久化的变更
        
        # 启动时加载
        if self.storage_path:
            self._load()
    
    def add(self, entry: MemoryEntry) -> str:
        """添加长期记忆"""
        if entry.timestamp == 0:
            entry.timestamp = time.time()
        
        self._entries[entry.id] = entry
        self._dirty = True
        return entry.id
    
    def add_experience(self, content: str, source: str = "", tags: list[str] | None = None, importance: float = 0.7) -> str:
        """快捷添加经验知识"""
        entry = MemoryEntry(
            type=MemoryType.EXPERIENCE,
            content=content,
            source=source,
            tags=tags or ["experience"],
            importance=importance,
        )
        return self.add(entry)
    
    def add_pattern(self, content: str, pattern_type: str = "", tags: list[str] | None = None) -> str:
        """快捷添加行为模式"""
        entry = MemoryEntry(
            type=MemoryType.PATTERN,
            content=content,
            source=pattern_type,
            tags=tags or ["pattern", pattern_type],
            importance=0.8,
        )
        return self.add(entry)
    
    def add_fact(self, content: str, source: str = "", tags: list[str] | None = None) -> str:
        """快捷添加项目事实"""
        entry = MemoryEntry(
            type=MemoryType.FACT,
            content=content,
            source=source,
            tags=tags or ["fact"],
            importance=0.6,
        )
        return self.add(entry)
    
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
        """搜索长期记忆（按重要性排序）"""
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
        
        # 按重要性降序
        results.sort(key=lambda e: e.importance, reverse=True)
        return results[:limit]
    
    def search_similar_project(self, project_type: str, project_name: str = "") -> list[MemoryEntry]:
        """搜索相似项目的经验"""
        results = []
        for entry in self._entries.values():
            if entry.type not in (MemoryType.EXPERIENCE, MemoryType.FACT, MemoryType.PATTERN):
                continue
            # 匹配项目类型标签
            if project_type.lower() in " ".join(entry.tags).lower():
                results.append(entry)
            # 或内容中包含项目类型
            elif project_type.lower() in entry.content.lower():
                results.append(entry)
        
        results.sort(key=lambda e: e.importance, reverse=True)
        return results[:5]
    
    def search_error_pattern(self, error_keyword: str) -> list[MemoryEntry]:
        """搜索相似错误的经验"""
        results = []
        for entry in self._entries.values():
            # 匹配错误类型、经验、模式
            if entry.type in (MemoryType.ERROR, MemoryType.EXPERIENCE, MemoryType.PATTERN):
                if error_keyword.lower() in entry.content.lower():
                    results.append(entry)
        
        results.sort(key=lambda e: e.importance, reverse=True)
        return results[:5]
    
    def remove(self, entry_id: str) -> bool:
        if entry_id in self._entries:
            del self._entries[entry_id]
            self._dirty = True
            return True
        return False
    
    def clear(self) -> int:
        count = len(self._entries)
        self._entries.clear()
        self._dirty = True
        return count
    
    def count(self) -> int:
        return len(self._entries)
    
    def save(self) -> bool:
        """持久化到文件"""
        if not self.storage_path:
            return False
        
        try:
            self.storage_path.mkdir(parents=True, exist_ok=True)
            data = {}
            for eid, entry in self._entries.items():
                entry_dict = entry.to_dict()
                # data 字段尝试序列化
                if entry.data is not None:
                    try:
                        json.dumps(entry.data, ensure_ascii=False)
                        entry_dict["data"] = entry.data
                    except (TypeError, ValueError):
                        entry_dict["data"] = str(entry.data)
                data[eid] = entry_dict
            
            save_path = self.storage_path / "long_term_memory.json"
            with open(save_path, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            
            self._dirty = False
            return True
        except Exception as e:
            return False
    
    def _load(self):
        """从文件加载"""
        if not self.storage_path:
            return
        
        save_path = self.storage_path / "long_term_memory.json"
        if not save_path.exists():
            return
        
        try:
            with open(save_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            
            for eid, entry_dict in data.items():
                entry = MemoryEntry(
                    id=entry_dict.get("id", eid),
                    type=MemoryType(entry_dict.get("type", "fact")),
                    content=entry_dict.get("content", ""),
                    data=entry_dict.get("data"),
                    importance=entry_dict.get("importance", 0.5),
                    timestamp=entry_dict.get("timestamp", 0),
                    tags=entry_dict.get("tags", []),
                    source=entry_dict.get("source", ""),
                    session_id=entry_dict.get("session_id", ""),
                )
                self._entries[entry.id] = entry
        except Exception:
            pass
    
    def get_relevant_for_prompt(self, project_type: str = "", task: str = "") -> str:
        """
        获取与当前任务相关的长期记忆，组装为 Prompt 文本
        
        用于注入到系统提示中，让 Agent 复用历史经验
        """
        parts = []
        
        # 项目相关经验
        if project_type:
            project_exp = self.search_similar_project(project_type)
            if project_exp:
                parts.append("## 相关项目经验")
                for exp in project_exp[:3]:
                    parts.append(f"- {exp.content}")
        
        # 任务相关经验
        if task:
            # 提取关键词
            keywords = [w for w in task.split() if len(w) > 2][:5]
            for kw in keywords:
                found = self.search(query=kw, limit=2)
                for f in found:
                    if f.content not in "\n".join(parts):
                        parts.append(f"- [{f.type.value}] {f.content}")
        
        return "\n".join(parts) if parts else ""
    
    def get_summary(self) -> dict:
        """获取长期记忆摘要"""
        type_counts = {}
        for entry in self._entries.values():
            t = entry.type.value
            type_counts[t] = type_counts.get(t, 0) + 1
        
        return {
            "total": len(self._entries),
            "dirty": self._dirty,
            "storage_path": str(self.storage_path) if self.storage_path else "",
            "type_counts": type_counts,
        }
