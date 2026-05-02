"""
LLM 响应缓存
=============
减少重复 LLM 调用，节省 Token 和延迟

核心设计：
1. 内容哈希键 —— 对 messages + tools + 参数 计算哈希，作为缓存键
2. TTL 过期 —— 缓存条目有时效性，过期自动失效
3. LRU 淘汰 —— 内存有限时淘汰最近最少使用的条目
4. Token 节省统计 —— 记录缓存命中节省的 Token 数
5. 语义感知 —— 工具调用结果不缓存（每次执行结果可能不同）

用法:
    cache = LLMCache(max_size=100, ttl_seconds=3600)
    
    # 查询缓存
    cached = cache.get(messages, tools, temperature, max_tokens)
    if cached:
        return cached  # 缓存命中，省掉一次 LLM 调用
    
    # 调用 LLM 后存入缓存
    response = llm.chat(messages, tools, temperature, max_tokens)
    cache.put(messages, tools, temperature, max_tokens, response)
"""

import hashlib
import json
import logging
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Optional

from .base import LLMResponse, FinishReason

logger = logging.getLogger(__name__)


@dataclass
class CacheEntry:
    """缓存条目"""
    key: str
    response: LLMResponse
    created_at: float = 0
    hit_count: int = 0
    tokens_saved: int = 0  # 此条目累计节省的 token
    
    @property
    def age_seconds(self) -> float:
        return time.time() - self.created_at
    
    def to_dict(self) -> dict:
        return {
            "key": self.key[:16] + "...",
            "hit_count": self.hit_count,
            "tokens_saved": self.tokens_saved,
            "age_seconds": round(self.age_seconds, 1),
        }


@dataclass
class CacheConfig:
    """缓存配置"""
    max_size: int = 100               # 最大缓存条目数
    ttl_seconds: float = 3600         # 缓存过期时间（秒），1小时
    enabled: bool = True              # 是否启用缓存
    cache_tool_calls: bool = False    # 是否缓存工具调用响应（通常不缓存）
    min_messages_length: int = 1      # 最少消息数才缓存（空消息不缓存）


@dataclass
class CacheStats:
    """缓存统计"""
    total_hits: int = 0
    total_misses: int = 0
    total_tokens_saved: int = 0
    total_entries: int = 0
    evictions: int = 0
    
    @property
    def hit_rate(self) -> float:
        total = self.total_hits + self.total_misses
        return self.total_hits / total if total > 0 else 0.0
    
    def to_dict(self) -> dict:
        return {
            "hits": self.total_hits,
            "misses": self.total_misses,
            "hit_rate": f"{self.hit_rate:.1%}",
            "tokens_saved": self.total_tokens_saved,
            "entries": self.total_entries,
            "evictions": self.evictions,
        }


class LLMCache:
    """
    LLM 响应缓存（LRU + TTL）
    
    线程安全，支持并发访问。
    """
    
    def __init__(self, config: CacheConfig | None = None):
        self.config = config or CacheConfig()
        self._cache: OrderedDict[str, CacheEntry] = OrderedDict()
        self._stats = CacheStats()
        self._lock = threading.Lock()
    
    @property
    def stats(self) -> CacheStats:
        return self._stats
    
    def _compute_key(
        self,
        messages: list[dict],
        tools: list[dict] | None = None,
        temperature: float = 0.3,
        max_tokens: int = 4096,
    ) -> str:
        """计算缓存键"""
        # 将 messages 序列化为稳定字符串
        # 注意：只取 content 和 role，忽略 tool_call_id 等不稳定字段
        normalized_msgs = []
        for msg in messages:
            normalized = {
                "role": msg.get("role", ""),
                "content": msg.get("content", "")[:500],  # 截断过长内容
            }
            normalized_msgs.append(normalized)
        
        # 构建哈希输入
        hash_input = json.dumps({
            "messages": normalized_msgs,
            "tools_count": len(tools) if tools else 0,
            "tools_hash": self._hash_tools(tools) if tools else "",
            "temperature": temperature,
            "max_tokens": max_tokens,
        }, sort_keys=True, ensure_ascii=False)
        
        return hashlib.sha256(hash_input.encode()).hexdigest()
    
    def _hash_tools(self, tools: list[dict]) -> str:
        """对工具定义计算哈希"""
        tool_names = sorted(t.get("function", {}).get("name", "") for t in tools)
        return hashlib.sha256("|".join(tool_names).encode()).hexdigest()[:16]
    
    def get(
        self,
        messages: list[dict],
        tools: list[dict] | None = None,
        temperature: float = 0.3,
        max_tokens: int = 4096,
    ) -> Optional[LLMResponse]:
        """
        查询缓存
        
        Returns:
            缓存命中的 LLMResponse，未命中返回 None
        """
        if not self.config.enabled:
            return None
        
        # 不缓存短消息
        if len(messages) < self.config.min_messages_length:
            return None
        
        key = self._compute_key(messages, tools, temperature, max_tokens)
        
        with self._lock:
            entry = self._cache.get(key)
            
            if entry is None:
                self._stats.total_misses += 1
                return None
            
            # TTL 检查
            if entry.age_seconds > self.config.ttl_seconds:
                del self._cache[key]
                self._stats.total_misses += 1
                self._stats.evictions += 1
                logger.debug(f"缓存过期: {key[:16]}...")
                return None
            
            # 不缓存工具调用（除非配置允许）
            if entry.response.has_tool_calls and not self.config.cache_tool_calls:
                del self._cache[key]
                self._stats.total_misses += 1
                return None
            
            # 命中
            entry.hit_count += 1
            tokens_saved = entry.response.total_tokens
            entry.tokens_saved += tokens_saved
            self._stats.total_hits += 1
            self._stats.total_tokens_saved += tokens_saved
            
            # LRU: 移到末尾
            self._cache.move_to_end(key)
            
            logger.debug(f"缓存命中: {key[:16]}... (节省 {tokens_saved} tokens)")
            return entry.response
    
    def put(
        self,
        messages: list[dict],
        tools: list[dict] | None = None,
        temperature: float = 0.3,
        max_tokens: int = 4096,
        response: LLMResponse | None = None,
    ) -> None:
        """
        存入缓存
        
        Args:
            messages: 对话消息
            tools: 工具定义
            temperature: 温度
            max_tokens: 最大 token
            response: LLM 响应
        """
        if not self.config.enabled:
            return
        
        if response is None:
            return
        
        # 不缓存错误响应
        if response.finish_reason == FinishReason.ERROR:
            return
        
        # 不缓存工具调用（除非配置允许）
        if response.has_tool_calls and not self.config.cache_tool_calls:
            return
        
        # 不缓存空内容
        if not response.content and not response.has_tool_calls:
            return
        
        # 不缓存短消息
        if len(messages) < self.config.min_messages_length:
            return
        
        key = self._compute_key(messages, tools, temperature, max_tokens)
        
        with self._lock:
            # LRU 淘汰
            while len(self._cache) >= self.config.max_size:
                oldest_key, _ = self._cache.popitem(last=False)
                self._stats.evictions += 1
                logger.debug(f"缓存淘汰: {oldest_key[:16]}...")
            
            entry = CacheEntry(
                key=key,
                response=response,
                created_at=time.time(),
            )
            self._cache[key] = entry
            self._stats.total_entries = len(self._cache)
    
    def invalidate(
        self,
        messages: list[dict],
        tools: list[dict] | None = None,
        temperature: float = 0.3,
        max_tokens: int = 4096,
    ) -> bool:
        """
        使指定缓存失效
        
        Returns:
            是否存在并已失效
        """
        key = self._compute_key(messages, tools, temperature, max_tokens)
        
        with self._lock:
            if key in self._cache:
                del self._cache[key]
                self._stats.total_entries = len(self._cache)
                return True
            return False
    
    def clear(self) -> int:
        """
        清空所有缓存
        
        Returns:
            清除的条目数
        """
        with self._lock:
            count = len(self._cache)
            self._cache.clear()
            self._stats.total_entries = 0
            return count
    
    def cleanup_expired(self) -> int:
        """
        清理过期条目
        
        Returns:
            清理的条目数
        """
        cleaned = 0
        
        with self._lock:
            expired_keys = [
                key for key, entry in self._cache.items()
                if entry.age_seconds > self.config.ttl_seconds
            ]
            
            for key in expired_keys:
                del self._cache[key]
                cleaned += 1
                self._stats.evictions += 1
            
            self._stats.total_entries = len(self._cache)
        
        if cleaned > 0:
            logger.info(f"清理过期缓存: {cleaned} 条")
        
        return cleaned
    
    def get_summary(self) -> dict:
        """获取缓存摘要"""
        return {
            "config": {
                "max_size": self.config.max_size,
                "ttl_seconds": self.config.ttl_seconds,
                "enabled": self.config.enabled,
            },
            "stats": self._stats.to_dict(),
        }


class CachedLLM:
    """
    带缓存的 LLM 代理
    
    包装任意 BaseLLM，在其上添加缓存层
    
    用法:
        real_llm = OpenAILLM(config)
        cached_llm = CachedLLM(real_llm, cache_config=CacheConfig(ttl_seconds=1800))
        
        # 使用 cached_llm 代替 real_llm
        response = cached_llm.chat(messages, tools)
    """
    
    def __init__(
        self,
        llm: 'BaseLLM',
        cache_config: CacheConfig | None = None,
    ):
        self._llm = llm
        self._cache = LLMCache(cache_config)
    
    @property
    def llm(self):
        return self._llm
    
    @property
    def cache(self) -> LLMCache:
        return self._cache
    
    @property
    def config(self):
        return self._llm.config
    
    def chat(
        self,
        messages: list[dict],
        tools: list[dict] | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> LLMResponse:
        """带缓存的 chat 调用"""
        temp = self._llm.config.temperature if temperature is None else temperature
        max_tok = self._llm.config.max_tokens if max_tokens is None else max_tokens
        
        # 1. 查缓存
        cached = self._cache.get(messages, tools, temp, max_tok)
        if cached is not None:
            logger.debug("LLM 缓存命中")
            return cached
        
        # 2. 调用 LLM
        response = self._llm.chat(messages, tools, temperature, max_tokens)
        
        # 3. 存缓存
        self._cache.put(messages, tools, temp, max_tok, response)
        
        return response
    
    def test_connection(self) -> bool:
        """测试连接"""
        return self._llm.test_connection()
    
    def chat_stream(self, *args, **kwargs):
        """流式调用（不缓存）"""
        if hasattr(self._llm, 'chat_stream'):
            return self._llm.chat_stream(*args, **kwargs)
        return self.chat(*args, **kwargs)
