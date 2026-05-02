"""
内嵌 LLM 决策提供者
====================
将 Engine 中原有的 LLM 调用逻辑抽离到这个 Provider。

工作方式：
- 接收 DecisionContext，构建 Prompt
- 调用 LLM 获取推理结果
- 解析 Tool Call 或纯文本响应
- 返回 DecisionResult
"""

from __future__ import annotations

import json
import time
import logging
from typing import Optional

from .base import (
    DecisionProvider,
    DecisionResult,
    DecisionContext,
    DecisionMode,
    ConfirmationRequest,
    ConfirmationResponse,
)

logger = logging.getLogger(__name__)


class EmbeddedLLMProvider(DecisionProvider):
    """
    内嵌 LLM 决策提供者
    
    适用于：有 API Key，LLM 自主决策，不需要外部干预
    等价于：原来的 Engine + LLM 直接驱动模式
    """
    
    def __init__(self, llm, prompt_manager=None, strategy_engine=None):
        """
        Args:
            llm: BaseLLM 实例
            prompt_manager: PromptManager 实例
            strategy_engine: PromptStrategyEngine 实例（可选，增强 Prompt）
        """
        super().__init__()
        self.llm = llm
        self.prompt_manager = prompt_manager
        self.strategy_engine = strategy_engine
        self._last_observation = ""
        self._last_success = True
        # 对话历史（OpenAI API 兼容格式）
        # 关键：assistant 带 tool_calls 时，后续必须有 tool 消息带 tool_call_id
        self._conversation_history: list[dict] = []
        # 待匹配的 tool_call_id 列表
        self._pending_tool_calls: list[dict] = []
    
    @property
    def mode(self) -> DecisionMode:
        return DecisionMode.EMBEDDED
    
    def decide(self, context: DecisionContext) -> DecisionResult:
        """调用 LLM 进行推理决策"""
        start = time.time()
        self._decision_count += 1
        
        # 构建 Prompt
        if self.prompt_manager:
            # 使用增强的 PromptManager
            prompt = self.prompt_manager.build_react_prompt(
                task=context.task,
                completed_steps=context.completed_steps_text,
                step_count=context.step_count,
                max_steps=context.max_steps,
                total_tokens=context.total_tokens,
                available_tools=context.available_tools_text,
                memory_context=context.memory_context,
                plan_context=context.plan_context,
                current_stage=context.current_stage,
                completed_stages=context.completed_stages,
                failed_stages=context.failed_stages,
                consecutive_errors=context.consecutive_errors,
                project_type=context.project_type,
                mock_mode=context.mock_mode,
                # 项目配置信息（之前缺失！）
                config_path=getattr(context, 'config_path', ''),
                base_url=getattr(context, 'base_url', ''),
                frontend_url=getattr(context, 'frontend_url', ''),
            )
            # 用 PromptManager 的系统消息 + 对话历史 + 当前prompt
            system_msg = self.prompt_manager.build_system_message()
            messages = [system_msg] + self._conversation_history + [
                {"role": "user", "content": prompt}
            ]
        else:
            # 降级：直接用 context 中的 messages
            messages = context.messages
        
        # 调用 LLM
        # 按阶段过滤工具定义，减少 token 消耗（47个全量约3000 token → 约15个约800 token）
        # 复用 engine.py 的 _get_stage_tools 映射逻辑，避免两套维护
        tools_to_send = context.available_tools
        _EXCLUDED = {"ask_user", "analyze_error", "adjust_strategy", "summarize_progress"}
        if tools_to_send and context.current_stage:
            from ..engine import AgentEngine, STAGE_TOOL_MAP
            stage_tool_names = STAGE_TOOL_MAP.get(context.current_stage, set())

            filtered = []
            for t in tools_to_send:
                fname = t.get('function', {}).get('name', '')
                if fname in stage_tool_names and fname not in _EXCLUDED:
                    filtered.append(t)
            
            if filtered:
                tools_to_send = filtered
        
        # ── 诊断模式：写入完整 request/response ──────────────────────
        import os, pathlib
        _diag_path = os.environ.get("LLM_DIAG_FILE", "")
        if _diag_path:
            try:
                _diag = {
                    "step": self._decision_count,
                    "stage": getattr(context, "current_stage", ""),
                    "messages_count": len(messages),
                    "tools_count": len(tools_to_send) if tools_to_send else 0,
                    "tools": [t.get("function", {}).get("name", "") for t in (tools_to_send or [])],
                    "last_user_message": messages[-1].get("content", "")[:500] if messages else "",
                    "system_message": messages[0].get("content", "")[:300] if messages else "",
                }
                with open(_diag_path, "a", encoding="utf-8") as _f:
                    _f.write(f"\n{'='*60}\n")
                    _f.write(f"[REQUEST step={self._decision_count}]\n")
                    _f.write(json.dumps(_diag, ensure_ascii=False, indent=2))
                    _f.write("\n")
            except Exception:
                pass
        # ─────────────────────────────────────────────────────────────

        response = self.llm.chat(
            messages=messages,
            tools=tools_to_send if tools_to_send else None,
        )
        
        duration_ms = int((time.time() - start) * 1000)
        tokens = response.total_tokens
        self._total_tokens += tokens

        # ── 诊断模式：写入 response ───────────────────────────────────
        if _diag_path:
            try:
                _resp_diag = {
                    "step": self._decision_count,
                    "tokens": tokens,
                    "duration_ms": duration_ms,
                    "has_tool_calls": response.has_tool_calls,
                    "tool_calls": [
                        {"name": tc.name, "arguments": tc.arguments}
                        for tc in (response.tool_calls or [])
                    ],
                    "content_preview": (response.content or "")[:500],
                    "raw_finish_reason": response.raw.get("choices", [{}])[0].get("finish_reason", "") if response.raw else "",
                }
                with open(_diag_path, "a", encoding="utf-8") as _f:
                    _f.write(f"[RESPONSE step={self._decision_count}]\n")
                    _f.write(json.dumps(_resp_diag, ensure_ascii=False, indent=2))
                    _f.write("\n")
            except Exception:
                pass
        # ─────────────────────────────────────────────────────────────
        
        # 更新对话历史（OpenAI API 兼容格式）
        self._update_history(response)
        
        # 解析响应
        result = DecisionResult(
            thought=response.content,
            tokens_used=tokens,
            duration_ms=duration_ms,
            provider_name=f"embedded-{self.llm.config.model}",
        )
        
        if response.has_tool_calls:
            for tc in response.tool_calls:
                result.tool_calls.append({
                    "name": tc.name,
                    "arguments": tc.arguments,
                })
        elif response.content:
            # 纯文本响应，检查是否任务完成
            completion_kw = ["任务完成", "全部完成", "测试完毕", "报告已生成", "执行结束"]
            if any(kw in response.content for kw in completion_kw):
                result.is_complete = True
        
        return result
    
    def _trim_history(self) -> None:
        """截断对话历史，基于 token 预算控制而非固定步数

        优化策略：
        - HISTORY_TOKEN_BUDGET 控制历史最大 token 数（约 2000 token）
        - 每步 assistant+tool 消息对 ≈ 400 token（thought 150 + obs 250 + overhead）
        - 因此动态步数限制 = HISTORY_TOKEN_BUDGET / 400 ≈ 5 步
        - tool_calls 和 tool 消息必须成对保留（OpenAI API 要求）
        """
        HISTORY_TOKEN_BUDGET = 2000  # 历史对话最多占 2000 token
        EST_TOKENS_PER_STEP = 400   # 每步 assistant+tool ≈ 400 token

        max_history = max(3, HISTORY_TOKEN_BUDGET // EST_TOKENS_PER_STEP)  # ≈ 5

        if len(self._conversation_history) <= max_history:
            return
        
        # 早期消息合并为摘要
        cut_start = len(self._conversation_history) - max_history
        
        # 向前查找：如果截断点落在 tool 消息上，需要连同对应的 assistant+tool_calls 一起保留
        if cut_start > 0:
            msg = self._conversation_history[cut_start]
            if msg.get("role") == "tool":
                for j in range(cut_start - 1, -1, -1):
                    prev = self._conversation_history[j]
                    if prev.get("role") == "assistant" and "tool_calls" in prev:
                        cut_start = j
                        break
        
        # 生成早期摘要（从被截断的消息中提取关键信息）
        if cut_start > 0:
            early_summary_parts = []
            for msg in self._conversation_history[:cut_start]:
                if msg.get("role") == "assistant" and msg.get("tool_calls"):
                    for tc in msg["tool_calls"]:
                        fname = tc.get("function", {}).get("name", "")
                        if fname:
                            early_summary_parts.append(fname)
            
            # 保留摘要消息
            summary_content = ""
            if early_summary_parts:
                summary_content = f"[历史摘要] 已执行工具: {'; '.join(early_summary_parts[:15])}"
            
            self._conversation_history = self._conversation_history[cut_start:]
            
            # 在开头插入摘要（紧跟 system 消息之后）
            if summary_content:
                self._conversation_history.insert(0, {
                    "role": "user",
                    "content": summary_content,
                })
                self._conversation_history.insert(1, {
                    "role": "assistant",
                    "content": "了解，继续推进。",
                })
        else:
            self._conversation_history = self._conversation_history[cut_start:]
    
    def _update_history(self, response) -> None:
        """更新对话历史，确保 OpenAI API 格式兼容
        
        OpenAI API 要求：
        1. assistant 消息如果有 tool_calls，必须作为完整消息（含 content + tool_calls）
        2. 对应的 tool 消息必须带 tool_call_id
        3. 每个 tool_call 必须有对应的 tool 消息
        """
        # 构建 assistant 消息
        if response.has_tool_calls:
            # 从原始响应提取标准格式的 tool_calls
            raw_tool_calls = []
            if response.raw:
                choices = response.raw.get("choices", [])
                if choices:
                    msg = choices[0].get("message", {})
                    raw_tool_calls = msg.get("tool_calls", [])
            
            if not raw_tool_calls:
                # 降级：手动构造 tool_calls
                raw_tool_calls = [
                    {
                        "id": f"call_{i}_{tc.name}",
                        "type": "function",
                        "function": {
                            "name": tc.name,
                            "arguments": json.dumps(tc.arguments, ensure_ascii=False),
                        }
                    }
                    for i, tc in enumerate(response.tool_calls)
                ]
            
            # 截断 content 防止 LLM 长推理进入历史后每步重复发送
            truncated_content = (response.content or "")[:150]
            if response.content and len(response.content) > 150:
                truncated_content += "..."
            assistant_msg = {
                "role": "assistant",
                "content": truncated_content,
                "tool_calls": raw_tool_calls,
            }
            self._conversation_history.append(assistant_msg)
            
            # 记录待匹配的 tool_call_id
            self._pending_tool_calls = raw_tool_calls[:]
        else:
            # 截断纯文本响应，防止长推理进入历史
            truncated_content = (response.content or "")[:150]
            if response.content and len(response.content) > 150:
                truncated_content += "..."
            self._conversation_history.append({
                "role": "assistant",
                "content": truncated_content,
            })
            # 纯文本响应时，不清空 pending_tool_calls（可能之前的 tool_calls 还没收到 observation）
        
        # 截断历史（成对保留 tool_calls + tool 消息）
        self._trim_history()
    
    def confirm(self, request: ConfirmationRequest) -> ConfirmationResponse:
        """内嵌模式不需要外部确认，直接批准"""
        return ConfirmationResponse(approved=True)
    
    def on_observation(self, tool_name: str, observation: str, success: bool) -> None:
        """接收工具执行结果，加入对话历史
        
        必须带 tool_call_id 以满足 OpenAI API 格式要求
        """
        self._last_observation = observation[:200]
        self._last_success = success
        
        # 查找对应的 tool_call_id
        tool_call_id = ""
        for i, tc in enumerate(self._pending_tool_calls):
            func = tc.get("function", {})
            if func.get("name") == tool_name:
                tool_call_id = tc.get("id", "")
                # 移除已匹配的
                self._pending_tool_calls.pop(i)
                break
        
        # 如果没有匹配的 tool_call_id，说明是 orphan tool 消息
        # OpenAI API 不允许没有对应 tool_calls 的 tool 消息
        # 此时将 observation 追加到最后一条 assistant 消息的 content 中
        if not tool_call_id:
            # 查找历史中是否有对应的 tool_call
            for msg in reversed(self._conversation_history):
                if msg.get("role") == "assistant" and "tool_calls" in msg:
                    for tc in msg.get("tool_calls", []):
                        if tc.get("function", {}).get("name") == tool_name:
                            tool_call_id = tc.get("id", "")
                            break
                    if tool_call_id:
                        break
        
        if tool_call_id:
            # 正常：有对应的 tool_call_id
            # observation 截断到 250 字符（从 500→300→250），减少对话历史体积
            tool_msg = {
                "role": "tool",
                "content": observation[:250],
                "tool_call_id": tool_call_id,
            }
            self._conversation_history.append(tool_msg)
        else:
            # 兜底：没有对应的 tool_call_id，将结果作为 user 消息追加
            # 这比添加孤儿 tool 消息更安全
            self._conversation_history.append({
                "role": "user",
                "content": f"[工具 {tool_name} 执行结果] {'成功' if success else '失败'}: {observation[:250]}",
            })
    
    def get_stats(self) -> dict:
        stats = super().get_stats()
        stats["llm_model"] = self.llm.config.model
        stats["llm_provider"] = self.llm.config.provider
        return stats
