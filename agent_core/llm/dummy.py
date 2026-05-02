"""
Dummy LLM
=========
模拟模式下的假 LLM，按规则返回预设的 Tool Call 序列
用于测试和联调，不需要真实 API
"""

import json
import time
from typing import Optional

from .base import BaseLLM, LLMConfig, LLMResponse, ToolCallInfo, FinishReason


class DummyLLM(BaseLLM):
    """
    模拟 LLM
    
    工作方式：
    - 按预设序列依次返回 Tool Call
    - 序列执行完后返回完成标记
    - 用于无 API 环境下的联调测试
    
    注意：当 Planner 调用 LLM 生成计划时，会消耗步骤索引。
    为避免此问题，使用 save_index/restore_index 机制保护步骤序列。
    """
    
    # 预设的标准执行序列（S1→S10 完整链路）
    # 注意：工具名必须与 s1_tools.py 等文件中定义的 name 一致（带 sX_ 前缀）
    DEFAULT_SEQUENCE = [
        {"name": "s1_parse_config", "arguments": {"config_path": ""}},
        {"name": "s1_classify_project", "arguments": {}},
        {"name": "s1_configure_weights", "arguments": {"project_type": "internal"}},
        {"name": "s2_generate_strategy", "arguments": {}},
        {"name": "s2_trim_scope", "arguments": {}},
        {"name": "s3_generate_api_cases", "arguments": {}},
        {"name": "s3_generate_ui_cases", "arguments": {}},
        {"name": "s3_generate_perf_cases", "arguments": {}},
        {"name": "s4_check_connectivity", "arguments": {}},
        {"name": "s4_prebuild_auth", "arguments": {}},
        {"name": "s5_execute_ui_tests", "arguments": {}},
        {"name": "s6_execute_api_tests", "arguments": {}},
        {"name": "s7_run_performance", "arguments": {}},
        {"name": "s7_analyze_stability", "arguments": {}},
        {"name": "s7_analyze_bottleneck", "arguments": {}},
        {"name": "s8_run_security_scan", "arguments": {}},
        {"name": "s8_detect_business_vulns", "arguments": {}},
        {"name": "s8_filter_false_positives", "arguments": {}},
        {"name": "s8_build_attack_chains", "arguments": {}},
        {"name": "s9_aggregate_results", "arguments": {}},
        {"name": "s9_evaluate_quality", "arguments": {}},
        {"name": "s9_assess_risk", "arguments": {}},
        {"name": "s9_decide_release", "arguments": {}},
        {"name": "s10_assemble_report", "arguments": {}},
        {"name": "s10_generate_docx", "arguments": {}},
        {"name": "s10_generate_html", "arguments": {}},
        {"name": "s10_generate_dashboard", "arguments": {}},
        {"name": "s10_save_knowledge", "arguments": {}},
    ]
    
    def __init__(self, sequence: list[dict] | None = None):
        config = LLMConfig(provider="dummy", model="dummy")
        super().__init__(config)
        self.sequence = sequence or self.DEFAULT_SEQUENCE
        self._index = 0
        self._planning_mode = False  # Planner 调用时不消耗步骤
    
    def enter_planning_mode(self):
        """进入规划模式——后续 chat 调用不消耗步骤索引"""
        self._planning_mode = True
    
    def exit_planning_mode(self):
        """退出规划模式"""
        self._planning_mode = False
    
    def chat(
        self,
        messages: list[dict],
        tools: list[dict] | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> LLMResponse:
        """按预设序列返回 Tool Call"""
        
        # 规划模式：返回空文本响应，不消耗步骤
        if self._planning_mode:
            return LLMResponse(
                content="规划模式：由规则引擎生成计划",
                tool_calls=[],
                finish_reason=FinishReason.STOP,
                usage={"prompt_tokens": 20, "completion_tokens": 10, "total_tokens": 30},
            )
        
        if self._index < len(self.sequence):
            step = self.sequence[self._index]
            self._index += 1
            
            tool_call = ToolCallInfo(
                id=f"call_{self._index}",
                name=step["name"],
                arguments=step.get("arguments", {}),
            )
            
            stage_name = step["name"]
            thought = f"执行 {stage_name}（步骤 {self._index}/{len(self.sequence)}）"
            
            return LLMResponse(
                content=thought,
                tool_calls=[tool_call],
                finish_reason=FinishReason.TOOL_CALL,
                usage={"prompt_tokens": 50, "completion_tokens": 30, "total_tokens": 80},
            )
        else:
            # 所有步骤完成
            return LLMResponse(
                content="全部测试阶段已完成，报告已生成。任务完成。",
                tool_calls=[],
                finish_reason=FinishReason.STOP,
                usage={"prompt_tokens": 30, "completion_tokens": 20, "total_tokens": 50},
            )
    
    def test_connection(self) -> bool:
        return True
