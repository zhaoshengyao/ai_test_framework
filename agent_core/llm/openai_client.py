"""
OpenAI 兼容客户端
==================
支持 OpenAI / DeepSeek / Qwen / Ollama 等兼容 API

P5 增强：
- 流式输出支持（SSE）
- StreamingLLM 集成
- EventBus 流式事件推送
"""

import json
import logging
from typing import Optional

import httpx

from .base import BaseLLM, LLMConfig, LLMResponse, ToolCallInfo, FinishReason
from .streaming import StreamingLLM, StreamChunk, StreamCallback, StreamConfig

logger = logging.getLogger(__name__)


class OpenAILLM(BaseLLM):
    """OpenAI 兼容 API 客户端"""
    
    def __init__(self, config: LLMConfig, stream_config: StreamConfig | None = None):
        super().__init__(config)
        self.base_url = (config.base_url or "https://api.openai.com/v1").rstrip("/")
        self.api_key = config.api_key
        self._stream_config = stream_config or StreamConfig()
        self._client = httpx.Client(
            base_url=self.base_url,
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            },
            timeout=httpx.Timeout(
                connect=15.0,     # 连接超时 15s
                read=config.timeout * 2,  # 读取超时 = 2×config.timeout（LLM 生成长响应可能慢）
                write=30.0,       # 写入超时 30s
                pool=10.0,        # 连接池超时 10s
            ),
        )
        
        # P5: 流式客户端（延迟初始化）
        self._streaming: Optional[StreamingLLM] = None
    
    @property
    def streaming(self) -> StreamingLLM:
        """获取流式客户端（懒加载）"""
        if self._streaming is None:
            self._streaming = StreamingLLM(
                base_url=self.base_url,
                api_key=self.api_key,
                model=self.config.model,
                timeout=self.config.timeout,
                stream_config=self._stream_config,
            )
        return self._streaming
    
    def chat(
        self,
        messages: list[dict],
        tools: list[dict] | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> LLMResponse:
        """调用 LLM Chat API"""
        
        payload = {
            "model": self.config.model,
            "messages": messages,
            "temperature": self.config.temperature if temperature is None else temperature,
            "max_tokens": self.config.max_tokens if max_tokens is None else max_tokens,
        }
        
        # 添加工具定义
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"
        
        try:
            # 429 + SSL/CONNECTION 重试逻辑（指数退避）
            max_retries = 3
            for attempt in range(max_retries + 1):
                try:
                    resp = self._client.post("/chat/completions", json=payload)
                except (httpx.ConnectError, httpx.ReadTimeout, httpx.PoolTimeout) as e:
                    # SSL / 连接错误，指数退避重试
                    if attempt < max_retries:
                        wait = 2 ** attempt  # 1s, 2s, 4s
                        logger.warning(f"连接异常，{wait}s 后重试 ({attempt+1}/{max_retries}): {type(e).__name__}")
                        import time
                        time.sleep(wait)
                        continue
                    raise  # 最后一次失败仍然抛出

                if resp.status_code == 429 and attempt < max_retries:
                    import time
                    wait = 2 ** attempt  # 1s, 2s, 4s
                    logger.warning(f"429 限频，{wait}s 后重试 ({attempt+1}/{max_retries})")
                    time.sleep(wait)
                    continue
                resp.raise_for_status()
                data = resp.json()
                break
            else:
                # 所有重试都失败
                resp.raise_for_status()
                data = resp.json()
        except httpx.HTTPStatusError as e:
            logger.error(f"LLM API HTTP 错误: {e.response.status_code} {e.response.text}")
            return LLMResponse(
                content=f"API 调用失败: HTTP {e.response.status_code}",
                finish_reason=FinishReason.ERROR,
            )
        except httpx.RequestError as e:
            logger.error(f"LLM API 请求异常: {e}")
            return LLMResponse(
                content=f"API 请求异常: {type(e).__name__}: {e}",
                finish_reason=FinishReason.ERROR,
            )
        except json.JSONDecodeError as e:
            logger.error(f"LLM API 响应解析失败: {e}")
            return LLMResponse(
                content="API 响应格式异常",
                finish_reason=FinishReason.ERROR,
            )
        
        return self._parse_response(data)
    
    def _parse_response(self, data: dict) -> LLMResponse:
        """解析 OpenAI 格式的响应"""
        choice = data.get("choices", [{}])[0]
        message = choice.get("message", {})
        
        # 文本内容（GLM thinking 模型 reasoning_content 不在 content 中，需合并兜底）
        content = message.get("content", "") or ""
        if not content:
            # GLM-4.5-air 等 thinking 模型将推理过程放在 reasoning_content
            reasoning = message.get("reasoning_content", "") or ""
            if reasoning:
                # 取推理内容前 300 字符作为可见内容（防止过长）
                content = f"[推理中] {reasoning[:300]}{'...' if len(reasoning) > 300 else ''}"
        
        # 工具调用
        tool_calls = []
        raw_tool_calls = message.get("tool_calls", [])
        for tc in raw_tool_calls:
            try:
                func = tc.get("function", {})
                args = json.loads(func.get("arguments", "{}"))
                tool_calls.append(ToolCallInfo(
                    id=tc.get("id", ""),
                    name=func.get("name", ""),
                    arguments=args,
                ))
            except (json.JSONDecodeError, KeyError) as e:
                logger.warning(f"工具调用解析失败: {e}")
        
        # 结束原因
        finish_reason_str = choice.get("finish_reason", "stop")
        if tool_calls:
            finish_reason = FinishReason.TOOL_CALL
        elif finish_reason_str == "length":
            finish_reason = FinishReason.LENGTH
        elif finish_reason_str in ("stop", "end_turn"):
            finish_reason = FinishReason.STOP
        else:
            finish_reason = FinishReason.STOP
        
        # Token 用量
        usage = data.get("usage", {})
        
        return LLMResponse(
            content=content,
            tool_calls=tool_calls,
            finish_reason=finish_reason,
            usage=usage,
            raw=data,
        )
    
    def test_connection(self) -> bool:
        """测试 API 连接"""
        try:
            resp = self.chat(
                messages=[{"role": "user", "content": "ping"}],
                max_tokens=10,
            )
            return resp.finish_reason != FinishReason.ERROR
        except Exception:
            return False
    
    def chat_stream(
        self,
        messages: list[dict],
        tools: list[dict] | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
        on_chunk: StreamCallback | None = None,
    ) -> LLMResponse:
        """
        流式调用 LLM Chat API（P5 新增）
        
        Args:
            messages: 对话消息列表
            tools: 工具定义列表
            temperature: 温度参数
            max_tokens: 最大 token 数
            on_chunk: 每个 chunk 的回调
        
        Returns:
            LLMResponse（流式结束后组装的完整响应）
        """
        return self.streaming.chat_stream(
            messages=messages,
            tools=tools,
            temperature=self.config.temperature if temperature is None else temperature,
            max_tokens=self.config.max_tokens if max_tokens is None else max_tokens,
            on_chunk=on_chunk,
        )
    
    def __del__(self):
        try:
            self._client.close()
        except Exception:
            pass
