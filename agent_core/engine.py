"""
ReAct 推理引擎（v2.0）
======================
AI Agent v2.0 核心——LLM 驱动的 Reasoning-Action-Observation 循环

v2.0 增强：
- Memory 系统集成（短期/长期/工作记忆）
- Planner 规划器集成（任务分解 + 动态调度）
- 计划驱动的 ReAct 循环（先规划再执行）
- 失败自动重新规划
- 会话管理
- v2.0.23: S5-S8 阶段并行执行支持

架构重构（v2.0.24）：
- 代码已拆分为 config.py / stage_manager.py / tool_executor.py / data_manager.py
- 本文件保留核心引擎逻辑，通过组合模式调用各子模块
"""

import json
import logging
import os
import time
from typing import Any, Optional, Callable, List, Tuple

from .config import AgentConfig, AgentResult, STAGE_TOOL_MAP, ALL_STAGES
from .context import AgentContext, StepRecord, WorkingData
from .llm.base import BaseLLM, LLMConfig, LLMResponse, FinishReason
from .llm.openai_client import OpenAILLM
from .memory.manager import MemoryManager
from .memory.base import MemoryType
from .planner.planner import Planner, Plan, PlanStep
from .prompts.templates import PromptManager
from .tools.base import BaseTool, ToolResult
from .tools.registry import ToolRegistry
from .tools.dependency import ToolDependencyManager
from .tools.mock_data import MockDataFactory, ExceptionSimulator
from .events import EventBus, AgentEvent, EventType, CLIEventListener
from .checkpoint import CheckpointManager, ResumeConfig
from .exceptions import ToolError, ParameterError, DependencyNotReadyError, RateLimitError, StageSkipError
from .stage_manager import StageManager
from .tool_executor import ToolExecutor
from .data_manager import DataManager
from .decision.base import DecisionProvider

logger = logging.getLogger(__name__)

# 向后兼容：重新导出 config 中的类和常量
AgentConfig = AgentConfig  # noqa: F811
AgentResult = AgentResult    # noqa: F811
STAGE_TOOL_MAP = STAGE_TOOL_MAP
ALL_STAGES = ALL_STAGES


class AgentEngine:
    """
    ReAct 推理引擎 v2.0（P6: DecisionProvider 解耦）

    核心循环：
    1. Planning: 分析任务，生成执行计划
    2. Decision: DecisionProvider 决定下一步（LLM/外部/混合）
    3. Action: 选择并执行工具
    4. Observation: 收集工具执行结果
    5. Reflection: 评估进展，必要时重新规划
    6. 更新记忆，进入下一轮

    三种驱动模式：
    - embedded: 内嵌 LLM 自主决策
    - external: 外部 Agent 驱动
    - hybrid:   内嵌 LLM + 关键决策点外部确认
    """

    def __init__(
        self,
        llm: BaseLLM,
        registry: ToolRegistry,
        config: AgentConfig | None = None,
        decision_provider: Optional['DecisionProvider'] = None,
    ):
        self.llm = llm
        self.registry = registry
        self.config = config or AgentConfig()
        self.prompt_mgr = PromptManager()

        # v2.0: Memory + Planner + Dependency
        self.memory = MemoryManager(
            long_term_path=self.config.long_term_path,
        )
        self.planner = Planner(llm=llm, memory=self.memory)
        self.dep_manager = ToolDependencyManager()

        # P6: DecisionProvider（决策与执行解耦）
        self.decision_provider = decision_provider
        self._using_provider = decision_provider is not None

        # P4: 异常模拟器
        self._exception_sim = ExceptionSimulator(
            enabled=self.config.simulate_failures,
            failure_rate=self.config.failure_rate,
        )

        # P4: 事件总线
        self.event_bus: Optional[EventBus] = None
        if self.config.enable_events:
            self.event_bus = self.config.event_bus or EventBus()
            # 自动挂载 CLI 监听器（verbose 模式下）
            if self.config.verbose:
                CLIEventListener.attach(self, verbose=True)

        # P4: 断点续跑
        self.checkpoint: Optional[CheckpointManager] = None
        if self.config.enable_checkpoint:
            self.checkpoint = CheckpointManager(
                output_dir=self.config.checkpoint_dir,
            )

        # 组合子模块
        self.stage_manager = StageManager(
            event_bus=self.event_bus,
            checkpoint=self.checkpoint,
            planner=self.planner,
        )
        self.tool_executor = ToolExecutor(
            registry=self.registry,
            dep_manager=self.dep_manager,
            config=self.config,
            ctx_provider=lambda: self._current_ctx,
            log_fn=self._log,
            get_stage_tools_fn=self.stage_manager.get_stage_tools,
            update_working_data_fn=self._do_update_working_data,
        )
        self.data_manager = DataManager(
            memory=self.memory,
            stage_manager=self.stage_manager,
            log_fn=self._log,
        )

        # 当前 ctx（由 run() 设置，供子模块通过 ctx_provider 访问）
        self._current_ctx: Optional[AgentContext] = None

        # 日志配置
        self._setup_logging()

    # ─────────────────────────────────────────
    def __getattr__(self, name: str):
        """自动委托给子模块（向后兼容）

        在 data_manager / tool_executor / stage_manager 中查找方法，
        若名称以单下划线开头，会同时尝试去掉下划线后的名称。
        """
        # 在子模块中查找
        for attr_name in ['data_manager', 'tool_executor', 'stage_manager']:
            try:
                obj = object.__getattribute__(self, attr_name)
            except AttributeError:
                continue

            # 先按原名称查找
            if hasattr(obj, name):
                return getattr(obj, name)

            # 若以单下划线开头，尝试去掉后查找（如 _update_working_data -> update_working_data）
            if name.startswith('_') and not name.startswith('__'):
                alt_name = name[1:]
                if hasattr(obj, alt_name):
                    return getattr(obj, alt_name)

        # 没找到，抛出 AttributeError
        raise AttributeError(f"'AgentEngine' object has no attribute '{name}'")

    # 类方法工厂
    # ─────────────────────────────────────────

    @classmethod
    def from_config(
        cls,
        llm_config: LLMConfig,
        tools: list[BaseTool] | None = None,
        agent_config: AgentConfig | None = None,
    ) -> "AgentEngine":
        """快速创建引擎"""
        llm = OpenAILLM(llm_config)
        registry = ToolRegistry()
        if tools:
            registry.register_batch(tools)
        return cls(llm=llm, registry=registry, config=agent_config)

    @classmethod
    def from_decision_provider(
        cls,
        decision_provider: 'DecisionProvider',
        registry: ToolRegistry,
        config: AgentConfig | None = None,
        llm: BaseLLM | None = None,
    ) -> "AgentEngine":
        """
        从 DecisionProvider 创建引擎（P6 新增）

        适用于外部驱动/混合模式，不需要 Engine 内部 LLM 决策
        """
        if llm is None:
            from .llm.dummy import DummyLLM
            llm = DummyLLM()

        engine = cls(llm=llm, registry=registry, config=config, decision_provider=decision_provider)
        return engine

    # ─────────────────────────────────────────
    # 主执行入口
    # ─────────────────────────────────────────

    def _infer_current_stage(self, ctx: 'AgentContext') -> str:
        """推断当前阶段（委托给 stage_manager）"""
        return self.stage_manager.infer_current_stage(ctx)

    # ─────────────────────────────────────
    # 向后兼容：委托方法（原 engine.py 拆分后保留）
    # ─────────────────────────────────────

    def _update_working_data(self, *args, **kwargs):
        """委托给 data_manager.update_working_data"""
        return self.data_manager.update_working_data(*args, **kwargs)

    def _execute_tools_parallel(self, *args, **kwargs):
        """委托给 tool_executor.execute_tools_parallel"""
        return self.tool_executor.execute_tools_parallel(*args, **kwargs)

    def _handle_tool_failure(self, *args, **kwargs):
        """委托给 tool_executor.handle_tool_failure"""
        return self.tool_executor.handle_tool_failure(*args, **kwargs)

    def run(
        self,
        task: str,
        config_path: str = "",
        mock_mode: bool = False,
        project_type: str = "",
    ) -> AgentResult:
        """
        执行 Agent 任务

        Args:
            task: 任务描述
            config_path: 项目配置文件路径
            mock_mode: 是否模拟模式
            project_type: 项目类型（辅助规划）

        Returns:
            AgentResult
        """
        start_time = time.time()
        ctx = AgentContext(task=task, config_path=config_path, mock_mode=mock_mode)
        self._current_ctx = ctx

        # ===== 初始化本次执行产出目录: output/run_YYYYMMDD_HHMMSS/ =====
        from shared import init_run_dir
        run_dir = init_run_dir()
        ctx.working_data.run_dir = str(run_dir)
        self._log(f"[RUN] 产出目录: {run_dir}")

        # ===== 修复 checkpoint 相对路径 =====
        if self.checkpoint and config_path:
            from pathlib import Path as _P
            _cfg_dir = _P(config_path).resolve().parent
            _cp = _P(self.config.checkpoint_dir)
            if not _cp.is_absolute():
                self.checkpoint.output_dir = _P(ctx.working_data.run_dir) / "checkpoints"
                self.checkpoint.output_dir.mkdir(parents=True, exist_ok=True)

        # ===== 断点恢复 =====
        resume_stage = ""
        if self.checkpoint:
            snapshot = self.checkpoint.load(self.config.resume_from)
            if snapshot:
                completed_in_snapshot = snapshot.get("meta", {}).get("completed_stages", [])
                _ALL = {"S1","S2","S3","S4","S5","S6","S7","S8","S9","S10"}
                _completed_set = {s.upper() for s in completed_in_snapshot}
                if _completed_set >= _ALL:
                    self._log("[NEW] 检测到上次完整运行的快照（全阶段已完成），忽略快照，全新开始")
                else:
                    resume_stage = self.checkpoint.get_resume_stage(snapshot)
                    self.checkpoint.restore_working_data(snapshot, ctx.working_data)
                    for stage in completed_in_snapshot:
                        ctx.completed_stages.add(stage.lower())
                    self._log(f"[RESUME] 断点恢复: 从阶段 {resume_stage} 继续（已完成: {completed_in_snapshot}）")
                    self._emit(EventType.ENGINE_START,
                              message=f"断点恢复: 从{resume_stage}继续",
                              task=task, tools=len(self.registry), resume=True)
            else:
                self._log("[NEW] 全新执行（无可用快照）")

        self._log("=" * 60)
        self._log("AI Agent v2.0 启动")
        self._log(f"任务: {task}")
        self._log(f"工具: {len(self.registry)} 个")
        self._log(f"规划器: {'启用' if self.config.enable_planner else '禁用'}")
        self._log(f"记忆系统: {'启用' if self.config.enable_memory else '禁用'}")
        if resume_stage:
            self._log(f"断点恢复: 从 {resume_stage} 继续")
        self._log("=" * 60)

        # 发出引擎启动事件
        self._emit(EventType.ENGINE_START, message="AI Agent v2.0 启动", task=task)

        # ===== 从配置文件预加载地址信息 =====
        config_loaded_ok = False
        if config_path:
            try:
                import yaml, re
                with open(config_path, 'r', encoding='utf-8') as f:
                    _cfg = yaml.safe_load(f) or {}
                def _resolve_env(obj):
                    if isinstance(obj, str):
                        m = re.match(r'^\$\{(\w+)\}$', obj.strip())
                        if m:
                            return os.environ.get(m.group(1), '')
                    elif isinstance(obj, dict):
                        return {k: _resolve_env(v) for k, v in obj.items()}
                    elif isinstance(obj, list):
                        return [_resolve_env(v) for v in obj]
                    return obj
                _cfg = _resolve_env(_cfg)
                _target = _cfg.get("target", {})
                ctx.working_data._base_url = _target.get("base_url", "")
                ctx.working_data._frontend_url = _target.get("frontend_url", "")
                ctx.working_data._api_doc_url = _target.get("api_doc_url", "")
                _project_name = _cfg.get("project_name", "")
                if _project_name:
                    from shared import set_project_name
                    set_project_name(_project_name)
                self._log(f"配置预加载: base_url={_target.get('base_url','')}")
                config_loaded_ok = True
            except Exception as e:
                self._log(f"[WARN] 配置预加载失败: {e}")
        else:
            config_loaded_ok = True

        # 记录用户任务到记忆
        self.memory.add_user_message(task)
        self.memory.working.update_stage("S1", "pending")

        # ===== Phase 1: 规划 =====
        plan = None
        if self.config.enable_planner and self.config.plan_first:
            self._log("\n[规划阶段] 生成执行计划...")
            if mock_mode:
                self._log("[规划阶段] mock模式，使用规则引擎（跳过LLM规划，节省token）")
                plan = self.planner._rule_based_plan(task, project_type)
                self.planner._plan = plan
            elif config_loaded_ok:
                plan = self.planner.create_plan(task, project_type=project_type)
            else:
                self._log("[规划阶段] 配置加载失败，使用规则引擎生成基础计划")
                plan = self.planner._rule_based_plan(task, project_type)
                self.planner._plan = plan
            self._log(f"计划生成完成: {plan.total_steps} 步, 策略: {plan.strategy}")
            self._emit(EventType.PLAN_CREATED, total_steps=plan.total_steps, strategy=plan.strategy)
            if self.config.verbose:
                self._log(plan.get_progress_text())

        # ===== Phase 2: 执行 =====
        system_msg = self.prompt_mgr.build_system_message()
        available_tools = self.registry.get_all_functions()

        current_stage = self.stage_manager.infer_current_stage(ctx)

        consecutive_failures = 0
        consecutive_429 = 0

        tool_fail_streak: dict = {}
        error_type_streak: dict = {}
        skipped_tools: set = set()

        _cache_stage: str = ""
        _cache_filtered_tools: list = []
        _cache_tools_text: str = ""
        _cache_plan_text: str = ""
        _cache_plan_version: int = -1

        step_num = 0
        effective_steps = 0
        max_effective = self.config.max_steps
        _last_stage = ""
        _stage_stuck_count = 0

        while effective_steps < max_effective:
            step_num += 1
            if step_num > max_effective * 3:
                self._log(f"总迭代次数超过 {max_effective * 3} 次上限，停止执行（大量幻觉工具名）")
                break

            if ctx.total_tokens >= self.config.max_tokens_budget:
                self._log(f"Token 预算耗尽 ({ctx.total_tokens})，停止执行")
                break

            self._log(f"\n--- 步骤 {step_num}/{max_effective} ---")

            memory_context = ""
            if self.config.enable_memory:
                memory_context = self.memory.get_relevant_context(
                    task=task, project_type=project_type,
                )

            current_stage = self.stage_manager.infer_current_stage(ctx)
            progress = ctx.get_progress_summary()

            # 空转检测
            if current_stage == _last_stage:
                _stage_stuck_count += 1
            else:
                _last_stage = current_stage
                _stage_stuck_count = 0
            if _stage_stuck_count > 0 and _stage_stuck_count % 10 == 0:
                self._log(f"⚠️ 在 {current_stage} 阶段已连续 {_stage_stuck_count} 步，可能空转")
            if _stage_stuck_count >= 15:
                self._log(f"⚡ {current_stage} 阶段空转 {_stage_stuck_count} 步，强制推进到下一阶段")
                self.stage_manager.force_advance_stage(ctx, current_stage)
                _stage_stuck_count = 0

            # 工具过滤缓存
            if current_stage != _cache_stage or not _cache_filtered_tools:
                current_stage_tools = self.stage_manager.get_stage_tools(current_stage)
                _cache_filtered_tools = [
                    t for t in available_tools
                    if t['function']['name'] in current_stage_tools
                    and t['function']['name'] not in ("ask_user", "analyze_error", "adjust_strategy", "summarize_progress")
                ]
                if not _cache_filtered_tools:
                    _cache_filtered_tools = available_tools
                _cache_tools_text = "\n".join(
                    f"- {t['function']['name']}: {t['function']['description'][:120]}"
                    for t in _cache_filtered_tools
                )
                _cache_stage = current_stage

            filtered_tools = [t for t in _cache_filtered_tools if t['function']['name'] not in skipped_tools]
            available_tools_text = _cache_tools_text

            # 计划上下文缓存
            plan_context = ""
            if plan:
                plan_version_now = plan.completed_steps
                if plan_version_now != _cache_plan_version:
                    _cache_plan_text = plan.to_prompt_text()
                    _cache_plan_version = plan_version_now
                plan_context = _cache_plan_text


            # 创建 DecisionRunner（从 engine.py 拆分）
            from .engine_runner import DecisionRunner
            _runner = DecisionRunner(
                engine=self, ctx=ctx, task=task,
                config_path=config_path, project_type=project_type,
                mock_mode=mock_mode, system_msg=system_msg, plan=plan,
            )

            if self._using_provider:
                should_break, consecutive_failures, tool_fail_streak, error_type_streak, skipped_tools, is_hallucination = _runner.run_with_provider(
                    step_num=step_num, ctx=ctx, task=task,
                    config_path=config_path, project_type=project_type, mock_mode=mock_mode,
                    current_stage=current_stage, progress=progress,
                    available_tools=filtered_tools, available_tools_text=available_tools_text,
                    filtered_tools=filtered_tools, memory_context=memory_context,
                    plan_context=plan_context, system_msg=system_msg,
                    plan=plan, consecutive_failures=consecutive_failures,
                    tool_fail_streak=tool_fail_streak,
                    error_type_streak=error_type_streak,
                    skipped_tools=skipped_tools,
                )
                if should_break:
                    break
                if is_hallucination:
                    self._log("   [幻觉步骤] 不计入有效步骤预算，继续执行")
                    continue
            else:
                should_break, consecutive_failures, consecutive_429, tool_fail_streak, error_type_streak, skipped_tools, plan = _runner.run_with_llm(
                    step_num=step_num, ctx=ctx, task=task,
                    config_path=config_path, project_type=project_type, mock_mode=mock_mode,
                    current_stage=current_stage, progress=progress,
                    available_tools=available_tools, available_tools_text=available_tools_text,
                    filtered_tools=filtered_tools, memory_context=memory_context,
                    plan_context=plan_context, system_msg=system_msg,
                    plan=plan, consecutive_failures=consecutive_failures,
                    consecutive_429=consecutive_429,
                    tool_fail_streak=tool_fail_streak,
                    error_type_streak=error_type_streak,
                    skipped_tools=skipped_tools,
                )
                if should_break:
                    break

            effective_steps += 1

        # ===== Phase 3: 收尾 =====
        duration = time.time() - start_time
        progress = ctx.get_progress_summary()
        summary = self._generate_summary(ctx)

        if self.config.enable_memory:
            self.memory.end_session(save=True)

        result = AgentResult(
            success=len(ctx.errors) == 0 or len(progress["completed_stages"]) >= 5,
            summary=summary,
            steps=ctx.steps,
            total_tokens=ctx.total_tokens,
            duration_seconds=round(duration, 2),
            working_data=ctx.working_data,
            error="; ".join(ctx.errors) if ctx.errors else "",
            plan=None,
            memory_summary=self.memory.get_summary() if self.config.enable_memory else None,
        )

        self._log("\n" + "=" * 60)
        status_msg = "执行完成" if result.success else "执行结束（有异常）"
        self._log(status_msg)
        self._log(f"总步骤: {len(ctx.steps)}, Token: {ctx.total_tokens}, 耗时: {duration:.1f}s")
        completed = ", ".join(progress["completed_stages"])
        self._log(f"完成阶段: {completed}")
        self._log("=" * 60)

        self._emit(
            EventType.ENGINE_END,
            message="执行完成" if result.success else "执行结束（有异常）",
            total_steps=len(ctx.steps),
            total_tokens=ctx.total_tokens,
            duration=round(duration, 1),
            completed_stages=progress["completed_stages"],
        )

        return result
