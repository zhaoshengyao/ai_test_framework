"""
Prompt 模板管理
===============
Agent 系统提示、工具使用指南、ReAct 推理模板

v2.0 增强：
- 记忆上下文注入
- 计划上下文注入
- 阶段进度追踪
"""

from string import Template


# ==================== 系统提示 ====================

SYSTEM_PROMPT = """你是「AI 全链路软件测试自动化系统」Agent v2.0。

## 工作模式
ReAct 循环：思考→选工具→执行→观察→下一步

## 执行顺序
S1→S2→S3→S4（顺序执行）→ S5/S6/S7/S8（可并行）→ S9（汇总评估）→ S10（报告）

## 核心规则
- **禁止调用 ask_user**：自动化模式无用户在线，信息从配置获取
- **第一步必须调用 s1_parse_config**：config_path 已在项目配置中提供
- 缺少信息时合理推断，不要停下来
- 阶段失败时：分析原因→重试/跳过/降级，在报告中说明
- 用中文沟通，推理清晰，参数准确
"""

# ==================== ReAct 推理模板 ====================

REACT_TEMPLATE = Template("""## 当前任务
$task_description

## 项目配置
$config_context

## 执行计划（待完成步骤）
$plan_context

## 当前状态
- 已用步骤: $step_count / $max_steps
- 已用 Token: $total_tokens

## 相关记忆
$memory_context

## 可用工具
$available_tools

请分析当前状态，决定下一步行动。如果所有必要步骤已完成，请给出最终总结。
""")


class PromptManager:
    """Prompt 模板管理器（P5 增强：集成 PromptStrategyEngine）"""
    
    def __init__(self):
        self.system_prompt = SYSTEM_PROMPT
        
        # P5: Prompt 策略引擎
        from .strategy import PromptStrategyEngine, PromptContext, CompressionConfig
        self.strategy_engine = PromptStrategyEngine()
        self._PromptContext = PromptContext
        
        # B1+B3 优化：记录上次注入阶段引导的阶段，避免每步重复注入
        # 仅在阶段首次出现时注入 STAGE_AWARE 模板 + Few-Shot
        self._last_injected_stage: str = ""
    
    def build_system_message(self) -> dict:
        """构建系统消息
        
        优化：不再附带 TOOLS_GUIDE（工具已在 function calling 定义中描述），
        减少 system prompt 体积约 600 token
        """
        return {
            "role": "system",
            "content": self.system_prompt,
        }
    
    def build_react_prompt(
        self,
        task: str,
        step_count: int,
        max_steps: int,
        total_tokens: int,
        available_tools: str,
        memory_context: str = "",
        plan_context: str = "",
        # P5 新增参数
        current_stage: str = "",
        completed_stages: list[str] | None = None,
        failed_stages: list[str] | None = None,
        consecutive_errors: int = 0,
        project_type: str = "",
        mock_mode: bool = False,
        # 新增：项目配置
        config_path: str = "",
        base_url: str = "",
        frontend_url: str = "",
        # 已废弃，仅保留兼容性，不再使用
        completed_steps: list[str] | None = None,
    ) -> str:
        """
        构建 ReAct 推理提示（P5 增强：策略感知）
        
        v2.0.3 变更: 移除 completed_steps 注入（build_messages 对话历史已包含完整步骤，
        两处同时注入会导致每步额外烧 500-1500 token）
        
        参数:
            current_stage: 当前阶段（S1-S10）
            completed_stages: 已完成阶段列表
            failed_stages: 失败阶段列表
            consecutive_errors: 连续错误数
            project_type: 项目类型
            mock_mode: 模拟模式
            config_path: 项目配置文件路径
            base_url: 目标系统后端地址
            frontend_url: 目标系统前端地址
        """
        # 构建项目配置上下文
        config_lines = []
        if config_path:
            config_lines.append(f"- 配置文件路径: {config_path}")
        if base_url:
            config_lines.append(f"- 后端地址: {base_url}")
        if frontend_url:
            config_lines.append(f"- 前端地址: {frontend_url}")
        if project_type:
            config_lines.append(f"- 项目类型: {project_type}")
        if mock_mode:
            config_lines.append("- 模式: Mock（模拟数据，不访问真实服务）")
        else:
            config_lines.append("- 模式: 真实测试（访问真实服务）")
        config_context = "\n".join(config_lines) if config_lines else "（未提供）"
        
        # 基础 ReAct Prompt
        base_prompt = REACT_TEMPLATE.substitute(
            task_description=task,
            config_context=config_context,
            step_count=step_count,
            max_steps=max_steps,
            total_tokens=total_tokens,
            available_tools=available_tools,
            memory_context=memory_context or "（无）",
            plan_context=plan_context or "（自由执行模式）",
        )
        
        # P5: 注入策略增强内容
        enhanced_parts = [base_prompt]
        
        # 构建 PromptContext
        ctx = self._PromptContext(
            current_stage=current_stage,
            completed_stages=completed_stages or [],
            failed_stages=failed_stages or [],
            step_count=step_count,
            max_steps=max_steps,
            consecutive_errors=consecutive_errors,
            project_type=project_type,
            mock_mode=mock_mode,
        )
        
        # 选择策略并注入增强 Prompt
        from .strategy import PromptStrategy
        strategy = self.strategy_engine.select_strategy(ctx)
        
        # B1+B3 优化：STAGE_AWARE 引导文本和 Few-Shot 只在「进入新阶段首步」注入
        # 同一阶段后续步骤不再重复注入，每步可节省 300-900 token
        is_new_stage = (current_stage != self._last_injected_stage)
        
        if strategy == PromptStrategy.STAGE_AWARE and current_stage:
            if is_new_stage:
                # 新阶段：注入完整引导 + Few-Shot，并更新标记
                stage_prompt = self.strategy_engine.build_stage_prompt(current_stage)
                if stage_prompt:
                    enhanced_parts.append(f"\n{stage_prompt}")
                
                few_shots = self.strategy_engine.get_few_shots(stage=current_stage)
                if few_shots:
                    examples_text = self._format_few_shots(few_shots)
                    enhanced_parts.append(f"\n## 参考示例\n{examples_text}")
                
                self._last_injected_stage = current_stage
            else:
                # 同阶段后续步骤：只注入一行简短提示，节省 token
                enhanced_parts.append(f"\n[当前阶段: {current_stage}，请继续执行]")
        
        elif strategy == PromptStrategy.ERROR_RECOVERY:
            recovery_prompt = self.strategy_engine.get_error_recovery_prompt()
            enhanced_parts.append(f"\n{recovery_prompt}")
        
        elif strategy == PromptStrategy.FAST_TRACK:
            fast_prompt = self.strategy_engine.get_fast_track_prompt(completed_stages or [])
            enhanced_parts.append(f"\n{fast_prompt}")
        
        # 添加下一阶段提示
        if completed_stages:
            next_hint = self.strategy_engine.get_next_stage_hint(completed_stages)
            if next_hint:
                enhanced_parts.append(f"\n[TIP] {next_hint}")
        
        return "\n".join(enhanced_parts)
    
    def _format_few_shots(self, examples: list[dict]) -> str:
        """格式化 Few-Shot 示例"""
        parts = []
        for i, ex in enumerate(examples, 1):
            parts.append(f"**示例{i}** - {ex.get('situation', '')}")
            parts.append(f"  推理: {ex.get('thought', '')}")
            parts.append(f"  行动: {ex.get('action', '')}")
            if ex.get('observation'):
                obs = ex['observation'][:100]
                parts.append(f"  结果: {obs}")
        return "\n".join(parts)
    
    def compress_history(self, steps: list[dict]) -> list[dict]:
        """压缩对话历史（P5 新增）"""
        return self.strategy_engine.compress_history(steps)
