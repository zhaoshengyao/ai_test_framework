"""
Agent 上下文管理
================
管理 ReAct 循环中的对话历史、工具结果、中间状态
"""

import json
import time
from dataclasses import dataclass, field
from typing import Any, Optional


@dataclass
class StepRecord:
    """单步执行记录"""
    step: int
    thought: str = ""         # LLM 的推理
    action: str = ""          # 调用的工具名
    action_input: dict = field(default_factory=dict)  # 工具参数
    observation: str = ""     # 工具返回结果
    timestamp: float = 0
    
    def to_message_pair(self) -> list[dict]:
        """转换为 assistant + tool 消息对（供 LLM 多轮对话）
        
        优化：thought 截断到 150 字符，observation 截断到 250 字符
        """
        msgs = []
        
        # assistant 消息：推理 + 工具调用（thought 截断到 100 字符）
        truncated_thought = self.thought[:100] if len(self.thought) > 100 else self.thought
        assistant_msg = {"role": "assistant", "content": truncated_thought}
        if self.action:
            assistant_msg["tool_calls"] = [{
                "id": f"call_{self.step}",
                "type": "function",
                "function": {
                    "name": self.action,
                    "arguments": json.dumps(self.action_input, ensure_ascii=False),
                }
            }]
        msgs.append(assistant_msg)
        
        # tool 消息：工具返回（observation 截断到 150 字符）
        if self.action:
            truncated_obs = self.observation[:150] if len(self.observation) > 150 else self.observation
            if len(self.observation) > 150:
                truncated_obs += "..."
            msgs.append({
                "role": "tool",
                "tool_call_id": f"call_{self.step}",
                "content": truncated_obs,
            })
        
        return msgs
    
    def to_message_pair_compressed(self, obs_limit: int = 150, thought_limit: int = 80) -> list[dict]:
        """转换为压缩版消息对（步骤数 > compress_threshold 时使用，更激进的截断节省 token）
        
        Args:
            obs_limit: observation 截断长度（默认150，比标准的250更短）
            thought_limit: thought 截断长度（默认80，比标准的150更短）
        """
        msgs = []
        
        truncated_thought = self.thought[:thought_limit] if len(self.thought) > thought_limit else self.thought
        if len(self.thought) > thought_limit:
            truncated_thought += "..."
        assistant_msg = {"role": "assistant", "content": truncated_thought}
        if self.action:
            assistant_msg["tool_calls"] = [{
                "id": f"call_{self.step}",
                "type": "function",
                "function": {
                    "name": self.action,
                    "arguments": json.dumps(self.action_input, ensure_ascii=False),
                }
            }]
        msgs.append(assistant_msg)
        
        if self.action:
            truncated_obs = self.observation[:obs_limit] if len(self.observation) > obs_limit else self.observation
            if len(self.observation) > obs_limit:
                truncated_obs += "..."
            msgs.append({
                "role": "tool",
                "tool_call_id": f"call_{self.step}",
                "content": truncated_obs,
            })
        
        return msgs


@dataclass
class WorkingData:
    """
    工作数据——替代原 PipelineData
    存储各阶段的中间结果，供后续工具使用
    """
    # S1
    project_config: Any = None
    requirements: list = field(default_factory=list)
    weight_config: Any = None
    classification: Any = None
    change_analysis: Any = None
    
    # S2
    strategy: Any = None
    scope: Any = None
    resource_estimate: Any = None
    
    # S3
    api_cases: list = field(default_factory=list)
    ui_cases: list = field(default_factory=list)
    perf_scenarios: list = field(default_factory=list)
    security_checks: list = field(default_factory=list)
    openapi_result: Any = None
    
    # S4
    connectivity: Any = None
    auth_pool: Any = None
    health: Any = None
    
    # S5
    ui_results: Any = None
    
    # S6
    api_results: Any = None
    
    # S7
    perf_results: Any = None
    stability_results: Any = None
    bottleneck_results: Any = None
    
    # S8
    zap_results: Any = None
    business_vulns: list = field(default_factory=list)
    filtered_alerts: list = field(default_factory=list)
    attack_chains: list = field(default_factory=list)
    
    # S9
    aggregated_result: Any = None
    quality_score: Any = None
    risk_assessment: Any = None
    release_decision: Any = None
    
    # S10
    report_data: Any = None
    report_files: dict = field(default_factory=dict)
    
    # 通用
    config_path: str = ""
    mock_mode: bool = False
    run_dir: str = ""  # 当前执行产出根目录 (output/run_YYYYMMDD_HHMMSS/)

    @property
    def execution_summaries(self) -> dict:
        """计算属性：自动从各域执行结果组装 s9_aggregate_results 需要的 execution_summaries"""
        result = {}
        if self.ui_results:
            result["ui"] = self.ui_results
        if self.api_results:
            result["api"] = self.api_results
        if self.perf_results:
            result["perf"] = self.perf_results
        if self.zap_results:
            result["security"] = self.zap_results
        if self.bottleneck_results:
            result["bottleneck"] = self.bottleneck_results
        return result
    
    def get_stage_data(self, stage: str) -> dict:
        """获取指定阶段的所有数据（使用统一映射表）"""
        from .tools.dependency import STAGE_FIELDS
        fields = STAGE_FIELDS.get(stage.lower(), set())
        return {f: getattr(self, f) for f in fields if getattr(self, f) is not None}
    
    def is_stage_completed(self, stage: str) -> bool:
        """判断阶段是否已完成（使用统一映射表）"""
        from .tools.dependency import STAGE_PRIMARY
        primary = STAGE_PRIMARY.get(stage.lower())
        if not primary:
            return False
        val = getattr(self, primary)
        if val is None:
            return False
        if isinstance(val, (list, dict)) and len(val) == 0:
            return False
        return True


class AgentContext:
    """Agent 上下文管理器"""
    
    def __init__(self, task: str, config_path: str = "", mock_mode: bool = False):
        self.task = task
        self.working_data = WorkingData(config_path=config_path, mock_mode=mock_mode)
        self.messages: list[dict] = []  # LLM 对话历史
        self.steps: list[StepRecord] = []
        self.total_tokens: int = 0
        self.start_time: float = time.time()
        self.completed_stages: set = set()
        self.errors: list[str] = []
    
    def add_step(self, step: StepRecord) -> None:
        """记录一步执行"""
        step.timestamp = time.time()
        self.steps.append(step)
    
    def get_completed_steps_text(self) -> list[str]:
        """获取已完成步骤的文本描述"""
        texts = []
        for s in self.steps:
            if s.action:
                status = "✅" if "✅" in s.observation else "❌"
                texts.append(f"{status} {s.action} → {s.observation[:100]}")
        return texts
    
    def build_messages(self, system_msg: dict, react_prompt: str, max_history: int = 5,
                       compress_threshold: int = 8) -> list[dict]:
        """构建完整的消息列表供 LLM 调用
        
        Args:
            system_msg: 系统消息
            react_prompt: 当前 ReAct 提示
            max_history: 最大保留的历史步骤数（默认8，防止对话无限增长烧 token）
            compress_threshold: 超过此步数时触发更激进的压缩（obs 200字符, thought 100字符）
        """
        msgs = [system_msg]
        
        # 添加对话历史（截断：只保留最近 max_history 步，避免 token 爆炸）
        recent_steps = self.steps[-max_history:] if len(self.steps) > max_history else self.steps
        
        # 如果截断了早期步骤，添加一条摘要替代
        if len(self.steps) > max_history:
            early = self.steps[:-max_history]
            early_summary_parts = []
            for s in early:
                if s.action:
                    status = "OK" if "成功" in s.observation or "OK" in s.observation else "FAIL"
                    early_summary_parts.append(f"{status} {s.action}")
            if early_summary_parts:
                msgs.append({
                    "role": "user",
                    "content": f"[历史摘要] 已完成 {len(early)} 步: {'; '.join(early_summary_parts)}"
                })
                msgs.append({
                    "role": "assistant",
                    "content": "了解，我已掌握之前的执行情况，继续推进。"
                })
        
        # 对近期步骤应用更激进的压缩（当总步骤超过阈值时）
        aggressive = len(self.steps) > compress_threshold
        
        for step in recent_steps:
            # 激进压缩：截断 observation 到 120, thought 到 60
            if aggressive:
                pair = step.to_message_pair_compressed(obs_limit=120, thought_limit=60)
            else:
                pair = step.to_message_pair()
            msgs.extend(pair)
        
        # 添加当前 ReAct 提示
        msgs.append({"role": "user", "content": react_prompt})
        
        return msgs
    
    def get_progress_summary(self) -> dict:
        """获取进度摘要"""
        completed = set()
        for stage in ["s1", "s2", "s3", "s4", "s5", "s6", "s7", "s8", "s9", "s10"]:
            if self.working_data.is_stage_completed(stage):
                completed.add(stage.upper())
        
        return {
            "total_steps": len(self.steps),
            "total_tokens": self.total_tokens,
            "elapsed_seconds": round(time.time() - self.start_time, 1),
            "completed_stages": sorted(completed),
            "errors": self.errors,
        }
