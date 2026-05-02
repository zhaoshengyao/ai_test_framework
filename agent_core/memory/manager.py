"""
记忆管理器
==========
统一管理三层记忆，提供高层 API
"""

import time
import uuid
from typing import Any, Optional

from .base import MemoryEntry, MemoryType
from .short_term import ShortTermMemory
from .long_term import LongTermMemory
from .working_memory import WorkingMemory


class MemoryManager:
    """
    记忆管理器
    
    职责：
    1. 统一管理短期/长期/工作记忆
    2. 记忆晋升：短期→长期（重要条目自动归档）
    3. 经验检索：根据当前任务从长期记忆中召回相关经验
    4. 状态注入：将记忆信息注入到 Prompt 中
    5. 会话管理：创建/切换/结束会话
    """
    
    def __init__(
        self,
        long_term_path: str = "",
        short_term_capacity: int = 100,
        session_id: str = "",
    ):
        self.session_id = session_id or uuid.uuid4().hex[:8]
        
        self.short_term = ShortTermMemory(max_entries=short_term_capacity)
        self.long_term = LongTermMemory(storage_path=long_term_path)
        self.working = WorkingMemory()
    
    # ========== 写入 API ==========
    
    def record_observation(self, tool_name: str, result_summary: str, success: bool = True, data: Any = None):
        """记录工具观察"""
        # 短期记忆
        self.short_term.add_observation(tool_name, result_summary, success)
        
        # 工作记忆更新阶段数据
        if data is not None:
            self.working.set_data(tool_name, data, source=tool_name)
        
        # 失败时记录到长期记忆（积累错误经验）
        if not success:
            self.long_term.add(MemoryEntry(
                type=MemoryType.ERROR,
                content=f"[{tool_name}] {result_summary}",
                source=tool_name,
                importance=0.8,
                tags=["error", tool_name],
                session_id=self.session_id,
            ))
    
    def record_decision(self, decision: str, reason: str = "", source: str = ""):
        """记录决策"""
        entry = MemoryEntry(
            type=MemoryType.DECISION,
            content=f"决策: {decision}" + (f" (原因: {reason})" if reason else ""),
            source=source,
            importance=0.7,
            tags=["decision"],
            session_id=self.session_id,
        )
        self.short_term.add(entry)
    
    def record_plan(self, plan_description: str, steps: list[dict] | None = None):
        """记录计划"""
        content = plan_description
        if steps:
            step_texts = [f"  {i+1}. {s.get('description', s.get('tool', ''))}" for i, s in enumerate(steps)]
            content += "\n步骤:\n" + "\n".join(step_texts)
        
        entry = MemoryEntry(
            type=MemoryType.PLAN,
            content=content,
            importance=0.8,
            tags=["plan"],
            session_id=self.session_id,
        )
        self.short_term.add(entry)
    
    def record_experience(self, content: str, tags: list[str] | None = None, importance: float = 0.7):
        """记录经验到长期记忆"""
        self.long_term.add_experience(content, tags=tags, importance=importance)
    
    def record_error(self, source: str, error_msg: str, tool_name: str = ""):
        """记录错误"""
        self.short_term.add_error(source, error_msg, tool_name)
    
    def add_user_message(self, content: str):
        """记录用户消息"""
        self.short_term.add_conversation("user", content)
    
    def add_assistant_message(self, content: str):
        """记录助手回复"""
        self.short_term.add_conversation("assistant", content)
    
    # ========== 检索 API ==========
    
    def get_relevant_context(self, task: str = "", project_type: str = "") -> str:
        """
        获取与当前任务相关的记忆上下文
        
        用于注入到 Prompt 中，让 Agent 拥有"记忆"
        
        v2.0.3 优化：长期记忆结果在任务内缓存（task+project_type不变时不重复读取），
        短期记忆（工作状态+最近错误）仍每步实时获取。
        """
        parts = []
        
        # 1. 工作记忆状态（实时，每步都变化）
        working_status = self.working.get_status_for_prompt()
        if working_status:
            parts.append("## 当前任务状态\n" + working_status)
        
        # 2. 最近的错误（实时，避免重复犯错）
        recent_errors = self.short_term.get_recent_errors(limit=3)
        if recent_errors:
            error_texts = [f"- {e.content}" for e in recent_errors]
            parts.append("## 最近错误\n" + "\n".join(error_texts))
        
        # 3. 长期记忆中的相关经验（A3 缓存：task+project_type 不变时复用）
        if project_type or task:
            cache_key = f"{task}|{project_type}"
            if not hasattr(self, '_long_term_cache') or self._long_term_cache_key != cache_key:
                self._long_term_cache_key: str = cache_key
                self._long_term_cache: str = self.long_term.get_relevant_for_prompt(
                    project_type=project_type, task=task,
                )
            if self._long_term_cache:
                parts.append("## 历史经验\n" + self._long_term_cache)
        
        return "\n\n".join(parts) if parts else ""
    
    def get_conversation_history(self, limit: int = 10) -> str:
        """获取对话历史文本"""
        return self.short_term.get_conversation_text()
    
    def search_experience(self, query: str, limit: int = 5) -> list[MemoryEntry]:
        """搜索经验"""
        return self.long_term.search(
            query=query,
            memory_type=MemoryType.EXPERIENCE,
            limit=limit,
        )
    
    # ========== 晋升机制 ==========
    
    def promote_to_long_term(self):
        """
        将短期记忆中的高重要性条目晋升到长期记忆
        
        规则：
        - 重要性 >= 0.8 的决策和经验
        - 失败的错误记录
        - 成功的策略记录
        """
        candidates = self.short_term.search(min_importance=0.8, limit=20)
        
        for entry in candidates:
            # 避免重复
            existing = self.long_term.search(
                query=entry.content[:50],
                memory_type=entry.type,
                limit=1,
            )
            if existing:
                continue
            
            # 晋升
            new_entry = MemoryEntry(
                type=entry.type,
                content=entry.content,
                data=entry.data,
                importance=entry.importance,
                tags=entry.tags + ["promoted"],
                source=entry.source,
                session_id=self.session_id,
            )
            self.long_term.add(new_entry)
    
    # ========== 会话管理 ==========
    
    def end_session(self, save: bool = True):
        """结束会话"""
        # 晋升重要条目
        self.promote_to_long_term()
        
        # 记录会话总结到长期记忆
        completed_stages = self.working.get_completed_stages()
        failed_stages = self.working.get_failed_stages()
        
        summary = f"会话 {self.session_id}: 完成 {len(completed_stages)} 阶段"
        if failed_stages:
            summary += f", 失败 {len(failed_stages)} 阶段 ({', '.join(failed_stages)})"
        
        self.long_term.add(MemoryEntry(
            type=MemoryType.EXPERIENCE,
            content=summary,
            importance=0.5,
            tags=["session_summary"],
            session_id=self.session_id,
        ))
        
        # 持久化
        if save:
            self.long_term.save()
    
    # ========== 快照 ==========
    
    def save_checkpoint(self, name: str = "") -> str:
        """保存检查点"""
        name = name or f"checkpoint_{int(time.time())}"
        self.working.save_snapshot(name)
        self.promote_to_long_term()
        self.long_term.save()
        return name
    
    # ========== 摘要 ==========
    
    def get_summary(self) -> dict:
        """获取整体记忆摘要"""
        return {
            "session_id": self.session_id,
            "short_term": self.short_term.get_summary(),
            "long_term": self.long_term.get_summary(),
            "working": self.working.get_summary(),
        }
