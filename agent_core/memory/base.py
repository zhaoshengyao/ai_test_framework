"""
Memory 基础定义
===============
记忆条目、类型枚举、统一接口
"""

import time
import uuid
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Optional


class MemoryType(str, Enum):
    """记忆类型"""
    CONVERSATION = "conversation"   # 对话记录
    OBSERVATION = "observation"     # 工具观察结果
    DECISION = "decision"           # 决策记录
    ERROR = "error"                 # 错误信息
    EXPERIENCE = "experience"       # 经验知识
    PLAN = "plan"                   # 计划/策略
    FACT = "fact"                   # 项目事实
    PREFERENCE = "preference"       # 用户偏好
    PATTERN = "pattern"             # 行为模式


@dataclass
class MemoryEntry:
    """记忆条目"""
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    type: MemoryType = MemoryType.FACT
    content: str = ""               # 记忆内容（文本描述）
    data: Any = None                # 结构化数据（可选）
    importance: float = 0.5         # 重要性 0-1
    timestamp: float = field(default_factory=time.time)
    tags: list[str] = field(default_factory=list)  # 标签（用于检索）
    source: str = ""                # 来源（工具名/阶段名）
    session_id: str = ""            # 会话ID
    
    @property
    def age_seconds(self) -> float:
        """条目年龄（秒）"""
        return time.time() - self.timestamp
    
    def to_dict(self) -> dict:
        """序列化为字典"""
        return {
            "id": self.id,
            "type": self.type.value,
            "content": self.content,
            "importance": self.importance,
            "timestamp": self.timestamp,
            "tags": self.tags,
            "source": self.source,
            "session_id": self.session_id,
        }
    
    def to_prompt_text(self) -> str:
        """转换为可注入 Prompt 的文本"""
        parts = [f"[{self.type.value}]"]
        if self.source:
            parts.append(f"({self.source})")
        parts.append(self.content)
        if self.tags:
            parts.append(f" #{' #'.join(self.tags)}")
        return " ".join(parts)


class BaseMemory:
    """记忆存储基类"""
    
    def add(self, entry: MemoryEntry) -> str:
        """添加记忆，返回ID"""
        raise NotImplementedError
    
    def get(self, entry_id: str) -> Optional[MemoryEntry]:
        """按ID获取"""
        raise NotImplementedError
    
    def search(
        self,
        query: str = "",
        memory_type: MemoryType | None = None,
        tags: list[str] | None = None,
        source: str = "",
        min_importance: float = 0.0,
        limit: int = 10,
    ) -> list[MemoryEntry]:
        """搜索记忆"""
        raise NotImplementedError
    
    def remove(self, entry_id: str) -> bool:
        """删除记忆"""
        raise NotImplementedError
    
    def clear(self) -> int:
        """清空所有记忆，返回删除数量"""
        raise NotImplementedError
    
    def count(self) -> int:
        """当前记忆数量"""
        raise NotImplementedError
