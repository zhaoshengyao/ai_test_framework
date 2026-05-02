"""
Ollama 本地 LLM 客户端
=======================
通过 Ollama 的 OpenAI 兼容接口访问本地部署的模型

核心能力：
1. OpenAI 兼容 —— Ollama 0.1.x+ 支持 /v1/chat/completions
2. 自动检测 —— 测试 Ollama 服务是否运行
3. 模型管理 —— 列出可用模型、自动拉取
4. 流式支持 —— 复用 StreamingLLM 的 SSE 解析
5. 超时容错 —— 本地模型推理较慢，自动延长超时
"""

import json
import logging
from typing import Optional

import httpx

from .base import BaseLLM, LLMConfig, LLMResponse, ToolCallInfo, FinishReason
from .streaming import StreamingLLM, StreamChunk, StreamCallback, StreamConfig

logger = logging.getLogger(__name__)


class OllamaLLM(BaseLLM):
    """
    Ollama 本地 LLM 客户端
    
    Ollama 从 0.1.x 版本开始支持 OpenAI 兼容接口，
    因此可以直接复用 OpenAI 格式的 chat 和 streaming。
    
    特殊处理：
    - Ollama 不需要 API Key，但需要 Ollama 服务运行中
    - 本地模型推理可能较慢，超时设置需要更长
    - Ollama 的 tool_calls 支持取决于模型（qwen2.5/llama3.1+支持）
    - 没有 API Key 时使用占位符 "ollama"
    """
    
    # Ollama 默认配置
    DEFAULT_BASE_URL = "http://localhost:11434"
    DEFAULT_TIMEOUT = 300  # 本地模型推理慢，5分钟超时
    DEFAULT_MODEL = "qwen2.5:7b"
    
    def __init__(
        self,
        config: LLMConfig | None = None,
        base_url: str = "",
        model: str = "",
        timeout: int = 0,
        stream_config: StreamConfig | None = None,
    ):
        # 兼容两种初始化方式
        if config is None:
            config = LLMConfig(
                provider="ollama",
                model=model or self.DEFAULT_MODEL,
                api_key="ollama",  # Ollama 不需要真实 key
                base_url=(base_url or self.DEFAULT_BASE_URL).rstrip("/") + "/v1",
                timeout=timeout or self.DEFAULT_TIMEOUT,
            )
        
        super().__init__(config)
        self.base_url = config.base_url.rstrip("/")
        self._stream_config = stream_config or StreamConfig()
        
        # 创建 HTTP 客户端（Ollama 不需要 Authorization header）
        self._client = httpx.Client(
            base_url=self.base_url,
            headers={
                "Content-Type": "application/json",
                # Ollama 忽略 Authorization，但兼容接口可能需要
                "Authorization": "Bearer ollama",
            },
            timeout=httpx.Timeout(config.timeout, read=config.timeout * 2),
        )
        
        # P5: 流式客户端
        self._streaming: Optional[StreamingLLM] = None
        
        # 连接状态
        self._is_available: Optional[bool] = None
    
    @property
    def streaming(self) -> StreamingLLM:
        """获取流式客户端（懒加载）"""
        if self._streaming is None:
            self._streaming = StreamingLLM(
                base_url=self.base_url,
                api_key="ollama",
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
        """调用 Ollama Chat API"""
        
        payload = {
            "model": self.config.model,
            "messages": messages,
            "temperature": self.config.temperature if temperature is None else temperature,
            "max_tokens": self.config.max_tokens if max_tokens is None else max_tokens,
        }
        
        # Ollama 0.1.x+ 支持 tools 参数
        # 但并非所有模型都支持 function calling
        if tools:
            payload["tools"] = tools
            # 不设置 tool_choice，让模型自行决定
            # Ollama 对 tool_choice 的支持不如 OpenAI 完善
        
        try:
            resp = self._client.post("/chat/completions", json=payload)
            resp.raise_for_status()
            data = resp.json()
        except httpx.HTTPStatusError as e:
            error_detail = ""
            try:
                error_detail = e.response.text[:200]
            except Exception:
                pass
            
            # Ollama 特殊错误处理
            if e.response.status_code == 404:
                error_msg = f"模型 '{self.config.model}' 未找到。请先运行: ollama pull {self.config.model}"
            elif e.response.status_code == 503:
                error_msg = "Ollama 服务正忙或模型加载中，请稍后重试"
            else:
                error_msg = f"Ollama API HTTP 错误: {e.response.status_code} {error_detail}"
            
            logger.error(error_msg)
            return LLMResponse(content=error_msg, finish_reason=FinishReason.ERROR)
        
        except httpx.ConnectError:
            error_msg = (f"无法连接 Ollama 服务 ({self.base_url})。"
                        f"请确认: 1) Ollama 已安装 2) 服务已启动(ollama serve) 3) 地址正确")
            logger.error(error_msg)
            self._is_available = False
            return LLMResponse(content=error_msg, finish_reason=FinishReason.ERROR)
        
        except httpx.RequestError as e:
            logger.error(f"Ollama API 请求异常: {e}")
            return LLMResponse(
                content=f"Ollama 请求异常: {type(e).__name__}: {e}",
                finish_reason=FinishReason.ERROR,
            )
        
        self._is_available = True
        return self._parse_response(data)
    
    def chat_stream(
        self,
        messages: list[dict],
        tools: list[dict] | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
        on_chunk: StreamCallback | None = None,
    ) -> LLMResponse:
        """流式调用 Ollama Chat API"""
        return self.streaming.chat_stream(
            messages=messages,
            tools=tools,
            temperature=self.config.temperature if temperature is None else temperature,
            max_tokens=self.config.max_tokens if max_tokens is None else max_tokens,
            on_chunk=on_chunk,
        )
    
    def _parse_response(self, data: dict) -> LLMResponse:
        """解析 OpenAI 格式的响应（Ollama 兼容）"""
        choice = data.get("choices", [{}])[0]
        message = choice.get("message", {})
        
        content = message.get("content", "") or ""
        
        # 工具调用
        tool_calls = []
        raw_tool_calls = message.get("tool_calls", [])
        for tc in raw_tool_calls:
            try:
                func = tc.get("function", {})
                args_str = func.get("arguments", "{}")
                if isinstance(args_str, str):
                    args = json.loads(args_str)
                else:
                    args = args_str  # Ollama 有时直接返回 dict
                
                tool_calls.append(ToolCallInfo(
                    id=tc.get("id", f"ollama_call_{len(tool_calls)}"),
                    name=func.get("name", ""),
                    arguments=args,
                ))
            except (json.JSONDecodeError, KeyError) as e:
                logger.warning(f"Ollama 工具调用解析失败: {e}")
        
        # 结束原因
        finish_reason_str = choice.get("finish_reason", "stop")
        if tool_calls:
            finish_reason = FinishReason.TOOL_CALL
        elif finish_reason_str == "length":
            finish_reason = FinishReason.LENGTH
        else:
            finish_reason = FinishReason.STOP
        
        # Token 用量（Ollama 可能不返回 usage）
        usage = data.get("usage", {})
        
        return LLMResponse(
            content=content,
            tool_calls=tool_calls,
            finish_reason=finish_reason,
            usage=usage,
            raw=data,
        )
    
    def test_connection(self) -> bool:
        """测试 Ollama 连接"""
        if self._is_available is False:
            # 之前连接失败，降低检测频率
            return False
        
        try:
            # 方式1: 直接调用 Ollama API
            resp = self._client.get("/models", timeout=5)
            if resp.status_code == 200:
                self._is_available = True
                return True
        except Exception:
            pass
        
        try:
            # 方式2: 通过 chat 接口测试
            resp = self.chat(
                messages=[{"role": "user", "content": "ping"}],
                max_tokens=5,
            )
            self._is_available = resp.finish_reason != FinishReason.ERROR
            return self._is_available
        except Exception:
            self._is_available = False
            return False
    
    def list_models(self) -> list[dict]:
        """
        列出 Ollama 可用模型
        
        Returns:
            [{"name": "qwen2.5:7b", "size": "4.7GB", ...}, ...]
        """
        try:
            # Ollama 原生 API（不是 /v1 前缀）
            base = self.base_url.replace("/v1", "")
            resp = httpx.get(f"{base}/api/tags", timeout=10)
            if resp.status_code == 200:
                data = resp.json()
                return data.get("models", [])
        except Exception as e:
            logger.warning(f"获取 Ollama 模型列表失败: {e}")
        return []
    
    def pull_model(self, model_name: str = "") -> bool:
        """
        拉取模型（如果本地不存在）
        
        Args:
            model_name: 模型名，为空则拉取当前配置的模型
        
        Returns:
            是否成功
        """
        target_model = model_name or self.config.model
        
        try:
            base = self.base_url.replace("/v1", "")
            resp = httpx.post(
                f"{base}/api/pull",
                json={"name": target_model},
                timeout=600,  # 拉取模型可能需要较长时间
            )
            return resp.status_code == 200
        except Exception as e:
            logger.error(f"拉取模型 {target_model} 失败: {e}")
            return False
    
    @property
    def is_available(self) -> bool:
        """Ollama 服务是否可用"""
        if self._is_available is None:
            self._is_available = self.test_connection()
        return self._is_available
    
    def __del__(self):
        try:
            self._client.close()
        except Exception:
            pass
