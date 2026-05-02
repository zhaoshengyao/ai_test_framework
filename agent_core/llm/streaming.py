"""
LLM 流式输出
=============
基于 SSE (Server-Sent Events) 的 OpenAI 兼容流式响应

核心能力：
1. SSE 流式解析 —— 逐 token 输出，改善用户等待体验
2. EventBus 集成 —— 流式内容实时推送到事件总线
3. 工具调用流式收集 —— 流式中识别 function_call 并组装
4. 增量回调 —— 每收到一个 chunk 触发回调
"""

import json
import logging
from dataclasses import dataclass, field
from typing import Callable, Optional, Generator

import httpx

from .base import BaseLLM, LLMConfig, LLMResponse, ToolCallInfo, FinishReason

logger = logging.getLogger(__name__)


@dataclass
class StreamChunk:
    """流式响应块"""
    content: str = ""           # 增量文本内容
    tool_name: str = ""         # 工具名（流式工具调用中逐步组装）
    tool_args_delta: str = ""   # 工具参数增量 JSON
    finish_reason: str = ""     # 结束原因
    chunk_index: int = 0        # 块索引
    
    @property
    def is_tool_call(self) -> bool:
        return bool(self.tool_name) or bool(self.tool_args_delta)
    
    @property
    def is_final(self) -> bool:
        return bool(self.finish_reason)


# 流式回调类型
StreamCallback = Callable[[StreamChunk], None]


@dataclass
class StreamConfig:
    """流式输出配置"""
    enabled: bool = True                # 是否启用流式
    chunk_buffer_size: int = 5          # 每 N 个 chunk 触发一次事件
    content_event_interval: float = 0.3 # 内容事件间隔（秒），避免事件过密
    emit_tool_calls: bool = True        # 是否通过事件发送工具调用


class StreamingLLM:
    """
    LLM 流式输出管理器
    
    职责：
    1. 管理 SSE 连接和流式解析
    2. 将流式 chunk 转换为 StreamChunk
    3. 通过 EventBus 实时推送
    4. 流式结束后组装完整的 LLMResponse
    """
    
    def __init__(
        self,
        base_url: str,
        api_key: str,
        model: str,
        timeout: int = 120,
        stream_config: StreamConfig | None = None,
    ):
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model = model
        self.timeout = timeout
        self.stream_config = stream_config or StreamConfig()
        
        self._client = httpx.Client(
            base_url=self.base_url,
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            },
            timeout=httpx.Timeout(timeout, read=timeout * 2),  # 流式读取需要更长超时
        )
    
    def chat_stream(
        self,
        messages: list[dict],
        tools: list[dict] | None = None,
        temperature: float = 0.3,
        max_tokens: int = 4096,
        on_chunk: StreamCallback | None = None,
    ) -> LLMResponse:
        """
        流式调用 LLM Chat API
        
        Args:
            messages: 对话消息列表
            tools: 工具定义列表
            temperature: 温度
            max_tokens: 最大 token 数
            on_chunk: 增量回调（每个 chunk 触发）
        
        Returns:
            LLMResponse（流式结束后组装的完整响应）
        """
        payload = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
            "stream": True,  # 启用流式
        }
        
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"
        
        # 流式累积状态
        accumulated_content = []
        tool_calls_map: dict[int, dict] = {}  # index -> {name, args_str}
        finish_reason = ""
        usage = {}
        total_tokens = 0
        chunk_count = 0
        
        try:
            with self._client.stream(
                "POST", "/chat/completions", json=payload,
            ) as resp:
                resp.raise_for_status()
                
                for line in resp.iter_lines():
                    if not line:
                        continue
                    
                    # SSE 格式: "data: {...}"
                    if not line.startswith("data: "):
                        continue
                    
                    data_str = line[6:]  # 去掉 "data: " 前缀
                    
                    # 流结束标记
                    if data_str.strip() == "[DONE]":
                        break
                    
                    try:
                        data = json.loads(data_str)
                    except json.JSONDecodeError:
                        continue
                    
                    # 解析 chunk
                    choices = data.get("choices", [])
                    if not choices:
                        continue
                    
                    choice = choices[0]
                    delta = choice.get("delta", {})
                    chunk_finish = choice.get("finish_reason", "")
                    
                    chunk_count += 1
                    chunk = StreamChunk(chunk_index=chunk_count)
                    
                    # 内容增量
                    content_delta = delta.get("content", "")
                    if content_delta:
                        accumulated_content.append(content_delta)
                        chunk.content = content_delta
                    
                    # 工具调用增量
                    tool_calls_delta = delta.get("tool_calls", [])
                    for tc_delta in tool_calls_delta:
                        tc_index = tc_delta.get("index", 0)
                        
                        if tc_index not in tool_calls_map:
                            tool_calls_map[tc_index] = {"name": "", "args_str": ""}
                        
                        # 工具名
                        func_delta = tc_delta.get("function", {})
                        name_delta = func_delta.get("name", "")
                        if name_delta:
                            tool_calls_map[tc_index]["name"] += name_delta
                            chunk.tool_name = name_delta
                        
                        # 工具参数
                        args_delta = func_delta.get("arguments", "")
                        if args_delta:
                            tool_calls_map[tc_index]["args_str"] += args_delta
                            chunk.tool_args_delta = args_delta
                    
                    # 结束原因
                    if chunk_finish:
                        finish_reason = chunk_finish
                        chunk.finish_reason = chunk_finish
                    
                    # Token 用量（通常在最后一个 chunk）
                    chunk_usage = data.get("usage", {})
                    if chunk_usage:
                        usage = chunk_usage
                    
                    # 触发回调
                    if on_chunk:
                        try:
                            on_chunk(chunk)
                        except Exception as e:
                            logger.warning(f"流式回调异常: {e}")
        
        except httpx.HTTPStatusError as e:
            logger.error(f"流式 API HTTP 错误: {e.response.status_code}")
            return LLMResponse(
                content=f"API 调用失败: HTTP {e.response.status_code}",
                finish_reason=FinishReason.ERROR,
            )
        except httpx.RequestError as e:
            logger.error(f"流式 API 请求异常: {e}")
            return LLMResponse(
                content=f"API 请求异常: {type(e).__name__}: {e}",
                finish_reason=FinishReason.ERROR,
            )
        
        # 组装完整响应
        full_content = "".join(accumulated_content)
        
        # 组装工具调用
        tool_calls = []
        for idx, tc_data in sorted(tool_calls_map.items()):
            try:
                args = json.loads(tc_data["args_str"]) if tc_data["args_str"] else {}
            except json.JSONDecodeError:
                args = {}
                logger.warning(f"工具参数解析失败: {tc_data['args_str'][:100]}")
            
            tool_calls.append(ToolCallInfo(
                id=f"call_stream_{idx}",
                name=tc_data["name"],
                arguments=args,
            ))
        
        # 确定 finish_reason
        if tool_calls:
            final_finish = FinishReason.TOOL_CALL
        elif finish_reason == "length":
            final_finish = FinishReason.LENGTH
        else:
            final_finish = FinishReason.STOP
        
        return LLMResponse(
            content=full_content,
            tool_calls=tool_calls,
            finish_reason=final_finish,
            usage=usage,
        )
    
    def chat_stream_generator(
        self,
        messages: list[dict],
        tools: list[dict] | None = None,
        temperature: float = 0.3,
        max_tokens: int = 4096,
    ) -> Generator[StreamChunk, None, LLMResponse]:
        """
        流式生成器模式
        
        Yields:
            StreamChunk 增量块
            
        Returns（生成器结束后的返回值）:
            LLMResponse 完整响应
        """
        # 此方法通过 yield 逐块返回，最后返回完整 LLMResponse
        # 但 Python generator 不能同时 yield 和 return 有意义的值
        # 所以我们通过实例变量存储最终结果
        payload = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
            "stream": True,
        }
        
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"
        
        accumulated_content = []
        tool_calls_map: dict[int, dict] = {}
        finish_reason = ""
        usage = {}
        
        try:
            with self._client.stream(
                "POST", "/chat/completions", json=payload,
            ) as resp:
                resp.raise_for_status()
                
                for line in resp.iter_lines():
                    if not line or not line.startswith("data: "):
                        continue
                    
                    data_str = line[6:]
                    if data_str.strip() == "[DONE]":
                        break
                    
                    try:
                        data = json.loads(data_str)
                    except json.JSONDecodeError:
                        continue
                    
                    choices = data.get("choices", [])
                    if not choices:
                        continue
                    
                    choice = choices[0]
                    delta = choice.get("delta", {})
                    chunk_finish = choice.get("finish_reason", "")
                    
                    chunk = StreamChunk()
                    
                    content_delta = delta.get("content", "")
                    if content_delta:
                        accumulated_content.append(content_delta)
                        chunk.content = content_delta
                    
                    for tc_delta in delta.get("tool_calls", []):
                        tc_index = tc_delta.get("index", 0)
                        if tc_index not in tool_calls_map:
                            tool_calls_map[tc_index] = {"name": "", "args_str": ""}
                        
                        func_delta = tc_delta.get("function", {})
                        name_delta = func_delta.get("name", "")
                        if name_delta:
                            tool_calls_map[tc_index]["name"] += name_delta
                            chunk.tool_name = name_delta
                        
                        args_delta = func_delta.get("arguments", "")
                        if args_delta:
                            tool_calls_map[tc_index]["args_str"] += args_delta
                            chunk.tool_args_delta = args_delta
                    
                    if chunk_finish:
                        finish_reason = chunk_finish
                        chunk.finish_reason = chunk_finish
                    
                    chunk_usage = data.get("usage", {})
                    if chunk_usage:
                        usage = chunk_usage
                    
                    yield chunk
        
        except (httpx.HTTPStatusError, httpx.RequestError) as e:
            logger.error(f"流式 API 异常: {e}")
            yield StreamChunk(content=f"\n[API错误: {e}]")
        
        # 存储最终结果
        full_content = "".join(accumulated_content)
        tool_calls = []
        for idx, tc_data in sorted(tool_calls_map.items()):
            try:
                args = json.loads(tc_data["args_str"]) if tc_data["args_str"] else {}
            except json.JSONDecodeError:
                args = {}
            tool_calls.append(ToolCallInfo(
                id=f"call_stream_{idx}",
                name=tc_data["name"],
                arguments=args,
            ))
        
        if tool_calls:
            final_finish = FinishReason.TOOL_CALL
        elif finish_reason == "length":
            final_finish = FinishReason.LENGTH
        else:
            final_finish = FinishReason.STOP
        
        self._last_stream_response = LLMResponse(
            content=full_content,
            tool_calls=tool_calls,
            finish_reason=final_finish,
            usage=usage,
        )
    
    def __del__(self):
        try:
            self._client.close()
        except Exception:
            pass
