"""
REPL 交互式 CLI
================
提供对话式测试执行体验，支持：
- 自然语言指令 → Agent 自动理解并执行
- 内置命令系统（/status, /plan, /skip, /pause 等）
- 实时进度展示
- 执行过程可暂停/恢复/跳过

核心设计：
- 基于 AgentEngine，但支持逐步交互
- 用户可随时介入调整执行策略
- 中间结果实时反馈
"""

import json
import logging
import sys
import time
import threading
from typing import Any, Optional, Callable

from ..engine import AgentEngine, AgentConfig, AgentResult
from ..context import AgentContext, StepRecord, WorkingData
from ..llm.base import BaseLLM, LLMConfig, LLMResponse, FinishReason
from ..llm.dummy import DummyLLM
from ..memory.manager import MemoryManager
from ..planner.planner import Planner, Plan
from ..prompts.templates import PromptManager
from ..tools.registry import ToolRegistry
from .commands import CommandHandler
from .progress import ProgressDisplay

logger = logging.getLogger(__name__)


class InteractiveCLI:
    """
    交互式 CLI
    
    工作模式：
    1. 用户输入任务或命令
    2. Agent 规划并逐步执行
    3. 每步执行后展示结果
    4. 用户可介入调整
    
    内置命令：
    - /help      显示帮助
    - /status    查看当前状态
    - /plan      查看/修改执行计划
    - /skip      跳过当前步骤
    - /pause     暂停执行
    - /resume    恢复执行
    - /redo      重做上一步
    - /config    查看配置
    - /memory    查看记忆
    - /quit      退出
    """

    # CLI 版本
    VERSION = "2.0.0"

    # 提示符
    PROMPT = "AI> "
    
    # 欢迎信息
    BANNER = r"""
╔══════════════════════════════════════════════════════════╗
║   AI 全链路软件测试自动化系统 v2.0 - 交互模式           ║
║   ReAct 引擎 + Memory + Planner                         ║
╚══════════════════════════════════════════════════════════╝
"""

    def __init__(
        self,
        llm: BaseLLM,
        registry: ToolRegistry,
        config: AgentConfig | None = None,
        config_path: str = "",
        mock_mode: bool = False,
        project_type: str = "",
    ):
        self.llm = llm
        self.registry = registry
        self.config = config or AgentConfig(verbose=True)
        self.config_path = config_path
        self.mock_mode = mock_mode
        self.project_type = project_type
        
        # 核心组件
        self.engine = AgentEngine(llm=llm, registry=registry, config=self.config)
        self.cmd_handler = CommandHandler(self)
        self.progress = ProgressDisplay()
        
        # 执行状态
        self._running = False
        self._paused = False
        self._current_step = 0
        self._plan: Plan | None = None
        self._result: AgentResult | None = None
        self._context: AgentContext | None = None
        
        # 回调
        self._step_callback: Optional[Callable] = None
        self._pause_event = threading.Event()
        self._pause_event.set()  # 默认不暂停

    # ========== 主循环 ==========

    def start(self):
        """启动交互式 CLI"""
        self._print_banner()
        self._running = True
        
        while self._running:
            try:
                user_input = input(self.PROMPT).strip()
                
                if not user_input:
                    continue
                
                # 内置命令
                if user_input.startswith("/"):
                    self._handle_command(user_input)
                else:
                    # 自然语言任务
                    self._handle_task(user_input)
                    
            except KeyboardInterrupt:
                print("\n\n使用 /quit 退出，或 Ctrl+C 再次中断")
                try:
                    input("按 Enter 继续...")
                except KeyboardInterrupt:
                    self._running = False
                    print("\n再见！")
            except EOFError:
                self._running = False
                print("\n再见！")
            except Exception as e:
                print(f"\n[ERR] 错误: {e}")
                logger.exception("CLI 错误")

    def stop(self):
        """停止 CLI"""
        self._running = False
        self._paused = False
        self._pause_event.set()

    # ========== 任务处理 ==========

    def _handle_task(self, task: str):
        """处理用户输入的自然语言任务"""
        print(f"\n[TASK] 任务: {task}")
        print("─" * 50)
        
        # 1. 规划
        if self.config.enable_planner:
            print("[PLAN] 正在规划...")
            self._plan = self.engine.planner.create_plan(
                task, project_type=self.project_type
            )
            self.progress.display_plan(self._plan)
            
            # 询问用户确认
            confirm = input("\n▶ 执行此计划？[Y/n/e(编辑)] ").strip().lower()
            if confirm == "n":
                print("已取消")
                return
            elif confirm == "e":
                self._edit_plan()
        
        # 2. 逐步执行
        print("\n[RUN] 开始执行...\n")
        self._execute_with_interaction(task)
        
        # 3. 展示结果
        if self._result:
            self.progress.display_result(self._result)

    def _execute_with_interaction(self, task: str):
        """交互式执行——每步后暂停，允许用户介入"""
        start_time = time.time()
        ctx = AgentContext(task=task, config_path=self.config_path, mock_mode=self.mock_mode)
        self._context = ctx
        
        # 记录到记忆
        self.engine.memory.add_user_message(task)
        
        # 构建 LLM 调用所需的内容
        system_msg = self.engine.prompt_mgr.build_system_message()
        available_tools = self.registry.get_all_functions()
        available_tools_text = "\n".join(
            f"- {t['function']['name']}: {t['function']['description'][:60]}"
            for t in available_tools
        )
        
        consecutive_failures = 0
        step_num = 0
        
        for step_num in range(1, self.config.max_steps + 1):
            # 暂停检查
            self._pause_event.wait()
            
            if not self._running:
                break
            
            # Token 预算检查
            if ctx.total_tokens >= self.config.max_tokens_budget:
                print("Token 预算耗尽，停止执行")
                break
            
            # 构建增强的 ReAct 提示
            memory_context = ""
            if self.config.enable_memory:
                memory_context = self.engine.memory.get_relevant_context(
                    task=task, project_type=self.project_type
                )
            
            plan_context = ""
            if self._plan:
                plan_context = self._plan.to_prompt_text()
            
            react_prompt = self.engine.prompt_mgr.build_react_prompt(
                task=task,
                completed_steps=ctx.get_completed_steps_text(),
                step_count=step_num,
                max_steps=self.config.max_steps,
                total_tokens=ctx.total_tokens,
                available_tools=available_tools_text,
                memory_context=memory_context,
                plan_context=plan_context,
            )
            
            messages = ctx.build_messages(system_msg, react_prompt)
            
            # 调用 LLM
            response = self.llm.chat(
                messages=messages,
                tools=available_tools if available_tools else None,
            )
            
            ctx.total_tokens += response.total_tokens
            
            # 处理错误
            if response.finish_reason == FinishReason.ERROR:
                print(f"[ERR] LLM 调用失败: {response.content}")
                ctx.errors.append(f"LLM 错误: {response.content}")
                consecutive_failures += 1
                if consecutive_failures >= 3:
                    print("[ERR] 连续3次LLM失败，终止执行")
                    break
                continue
            
            consecutive_failures = 0
            
            # 处理工具调用
            if response.has_tool_calls:
                for tc in response.tool_calls:
                    self._current_step = step_num
                    
                    # 展示将要执行的工具
                    self.progress.display_step(step_num, tc.name, tc.arguments, self.config.max_steps)
                    
                    # 执行工具（走依赖注入路径，与引擎主流程一致）
                    result = self.engine._execute_tool_with_context(
                        tc.name, tc.arguments, ctx
                    )
                    observation = result.to_observation()
                    tool_success = result.success
                    
                    # 展示结果
                    self.progress.display_observation(tc.name, observation, tool_success)
                    
                    # 记录步骤
                    step = StepRecord(
                        step=step_num,
                        thought=response.content,
                        action=tc.name,
                        action_input=tc.arguments,
                        observation=observation,
                    )
                    ctx.add_step(step)
                    
                    # 记录到记忆
                    self.engine.memory.record_observation(
                        tool_name=tc.name,
                        result_summary=observation[:200],
                        success=tool_success,
                    )
                    
                    # 更新计划步骤状态
                    if self._plan:
                        self.engine._update_plan_step(self._plan, tc.name, tool_success, observation[:100])
                        # 展示计划进度
                        self.progress.display_plan_progress(self._plan)
                    
                    # 检查是否需要重新规划
                    if self._plan and self.engine.planner.should_replan(tc.name, tool_success, observation):
                        print("\n[REPLAN] 触发重新规划...")
                        self._plan = self.engine.planner.replan(
                            reason=f"工具 {tc.name} 执行{'失败' if not tool_success else '异常'}",
                            failed_step=self.engine._find_plan_step(self._plan, tc.name),
                        )
                        if self._plan:
                            self.progress.display_plan(self._plan)
                    
                    # 交互式暂停——询问用户是否继续
                    if not tool_success:
                        action = input("\n[WARN] 步骤失败，继续？[Y/s(kip)/r(etry)/q(uit)] ").strip().lower()
                        if action == "s":
                            continue
                        elif action == "r":
                            # 重试（走依赖注入路径）
                            retry_result = self.engine._execute_tool_with_context(tc.name, tc.arguments, ctx)
                            retry_obs = retry_result.to_observation()
                            self.progress.display_observation(tc.name, retry_obs, retry_result.success)
                        elif action == "q":
                            self._running = False
                            break
            else:
                # LLM 没有调用工具
                content = response.content.strip()
                if not content:
                    continue
                
                self.engine.memory.add_assistant_message(content[:200])
                
                if self.engine._is_task_complete(content, ctx):
                    print(f"\n[OK] {content}")
                    ctx.add_step(StepRecord(step=step_num, thought=content))
                    break
                else:
                    print(f"[THINK] {content[:200]}")
                    ctx.add_step(StepRecord(step=step_num, thought=content))
        
        # 收尾
        duration = time.time() - start_time
        summary = self.engine._generate_summary(ctx)
        
        if self.config.enable_memory:
            self.engine.memory.end_session(save=True)
        
        self._result = AgentResult(
            success=len(ctx.errors) == 0 or len(ctx.steps) > 0,
            summary=summary,
            steps=ctx.steps,
            total_tokens=ctx.total_tokens,
            duration_seconds=round(duration, 2),
            working_data=ctx.working_data,
            error="; ".join(ctx.errors) if ctx.errors else "",
            plan={"task": self._plan.task, "steps": [s.to_dict() for s in self._plan.steps], "strategy": self._plan.strategy} if self._plan else None,
            memory_summary=self.engine.memory.get_summary() if self.config.enable_memory else None,
        )

    # ========== 命令处理 ==========

    def _handle_command(self, input_str: str):
        """处理内置命令"""
        parts = input_str.split(maxsplit=1)
        cmd = parts[0].lower()
        args = parts[1] if len(parts) > 1 else ""
        
        self.cmd_handler.handle(cmd, args)

    # ========== 辅助方法 ==========

    def _print_banner(self):
        """打印欢迎信息"""
        print(self.BANNER)
        print(f"  LLM: {self.llm.config.provider}/{self.llm.config.model}")
        print(f"  工具: {len(self.registry)} 个")
        print(f"  模拟模式: {'是' if self.mock_mode else '否'}")
        print(f"  记忆系统: {'启用' if self.config.enable_memory else '禁用'}")
        print(f"  规划器: {'启用' if self.config.enable_planner else '禁用'}")
        print()
        print("  输入任务描述开始测试，或 /help 查看命令")
        print("─" * 60)

    def _edit_plan(self):
        """编辑执行计划"""
        if not self._plan:
            print("没有可编辑的计划")
            return
        
        print("\n当前计划:")
        for i, step in enumerate(self._plan.steps):
            print(f"  {i+1}. [{step.status}] {step.description} ({step.tool})")
        
        print("\n操作:")
        print("  skip <编号>  - 跳过步骤")
        print("  add <工具名> - 添加步骤")
        print("  done         - 完成编辑")
        
        while True:
            edit_input = input("编辑> ").strip()
            if not edit_input or edit_input == "done":
                break
            elif edit_input.startswith("skip "):
                try:
                    idx = int(edit_input.split()[1]) - 1
                    if 0 <= idx < len(self._plan.steps):
                        self._plan.steps[idx].status = "skipped"
                        print(f"  已跳过: {self._plan.steps[idx].description}")
                except (ValueError, IndexError):
                    print("  无效编号")
            elif edit_input.startswith("add "):
                tool_name = edit_input.split()[1]
                if self.registry.get(tool_name):
                    new_step = self._plan.steps[-1]  # 参考最后一步
                    self._plan.steps.append(type(new_step)(
                        id=f"step_{len(self._plan.steps)+1}",
                        description=f"手动添加: {tool_name}",
                        tool=tool_name,
                        stage="",
                        priority=len(self._plan.steps),
                    ))
                    print(f"  已添加: {tool_name}")
                else:
                    print(f"  工具不存在: {tool_name}")

    # ========== 属性 ==========

    @property
    def current_status(self) -> dict:
        """获取当前状态"""
        return {
            "running": self._running,
            "paused": self._paused,
            "current_step": self._current_step,
            "has_plan": self._plan is not None,
            "plan_progress": f"{self._plan.completed_steps}/{self._plan.total_steps}" if self._plan else "N/A",
            "memory_summary": self.engine.memory.get_summary() if self.config.enable_memory else None,
        }
