"""
DecisionRunner —— 从 engine.py 拆分
封装 _run_with_provider 和 _run_with_llm 两大分支
"""

import json
import logging
from typing import Any, Dict, List, Optional, Tuple

from ..context import AgentContext, StepRecord
from ..prompts.templates import PromptManager
from ..tools.base import ToolResult
from ..tools.registry import ToolRegistry
from ..events import EventBus, EventType
from ..config import STAGE_TOOL_MAP, ALL_STAGES

logger = logging.getLogger(__name__)


class DecisionRunner:
    """
    将 engine.py 中 _run_with_provider / _run_with_llm 两个大方法
    提取到本类，保持参数和返回值的兼容。
    """

    def __init__(
        self,
        engine: "AgentEngine",   # 反向引用，访问 llm / tool_executor / data_manager 等
        ctx: AgentContext,
        task: str,
        config_path: str,
        project_type: str,
        mock_mode: bool,
        system_msg: str,
        plan,
    ):
        self.engine = engine
        self.ctx = ctx
        self.task = task
        self.config_path = config_path
        self.project_type = project_type
        self.mock_mode = mock_mode
        self.system_msg = system_msg
        self.plan = plan
        self.prompt_mgr = PromptManager()

    # ─────────────────────────────────────────
    # DecisionProvider 分支
    # ─────────────────────────────────────────

    def run_with_provider(
        self,
        step_num: int,
        current_stage: str,
        progress: dict,
        available_tools: list,
        available_tools_text: str,
        filtered_tools: list,
        memory_context: str,
        plan_context: str,
        consecutive_failures: int,
        tool_fail_streak: dict,
        error_type_streak: dict,
        skipped_tools: set,
    ) -> Tuple[bool, int, dict, dict, set, bool]:
        """对应原 _run_with_provider()，完整逻辑"""
        from ..decision.base import DecisionContext as DCtx

        _hallucination = False
        engine = self.engine
        ctx = self.ctx

        decision_ctx = DCtx(
            task=self.task,
            step_count=step_num,
            max_steps=engine.config.max_steps,
            total_tokens=ctx.total_tokens,
            current_stage=current_stage,
            completed_stages=progress["completed_stages"],
            failed_stages=[],
            completed_steps_text=ctx.get_completed_steps_text(),
            available_tools=available_tools,
            available_tools_text=available_tools_text,
            memory_context=memory_context,
            plan_context=plan_context,
            project_type=self.project_type,
            mock_mode=self.mock_mode,
            consecutive_errors=consecutive_failures,
            errors=ctx.errors[-3:],
            messages=[],
            config_path=self.config_path,
            base_url=getattr(ctx.working_data, '_base_url', ''),
            frontend_url=getattr(ctx.working_data, '_frontend_url', ''),
        )

        engine._log(f"[{engine.decision_provider.mode.value}] 决策中...")
        try:
            decision = engine.decision_provider.decide(decision_ctx)
        except Exception as e:
            err_msg = str(e)
            engine._log(f"[ERROR] DecisionProvider.decide() 异常: {err_msg}")
            ctx.errors.append(f"决策异常: {err_msg}")
            consecutive_failures += 1
            if any(kw in err_msg for kw in ["429", "限频", "充值", "资源不足"]):
                engine._log("⚠️ DecisionProvider 触发 429 错误，终止执行")
                return (True, consecutive_failures, tool_fail_streak, error_type_streak, skipped_tools, _hallucination)
            if consecutive_failures >= 3:
                engine._log("连续3次决策失败，终止执行")
                return (True, consecutive_failures, tool_fail_streak, error_type_streak, skipped_tools, _hallucination)
            return (False, consecutive_failures, tool_fail_streak, error_type_streak, skipped_tools, _hallucination)

        ctx.total_tokens += decision.tokens_used

        if decision.is_complete:
            engine._log("任务完成！")
            ctx.add_step(StepRecord(step=step_num, thought=decision.thought))
            return (True, consecutive_failures, tool_fail_streak, error_type_streak, skipped_tools, _hallucination)

        if decision.has_tool_calls:
            _any_real_tool = False
            for tc in decision.tool_calls:
                tool_name = tc["name"]
                tool_args = tc.get("arguments", {})

                if tool_name in skipped_tools:
                    cur_stage_tools = STAGE_TOOL_MAP.get(current_stage, set())
                    all_stage_skipped = bool(cur_stage_tools) and cur_stage_tools.issubset(skipped_tools)
                    next_stage = ""
                    if current_stage in ALL_STAGES:
                        idx = ALL_STAGES.index(current_stage)
                        if idx + 1 < len(ALL_STAGES):
                            next_stage = ALL_STAGES[idx + 1]

                    if all_stage_skipped and next_stage:
                        skip_hint = (
                            f"[STAGE_SKIP] {current_stage} 阶段的所有工具均已因连续失败被跳过。"
                            f"请立即进入 {next_stage} 阶段，调用对应工具继续执行。"
                        )
                    else:
                        skip_hint = f"[SKIP] 工具 {tool_name} 因连续失败已被跳过，请调用其他工具。"

                    engine._log(f"⚡ 工具 {tool_name} 已被跳过（连续失败），注入提示引导 LLM 换策略")
                    ctx.add_step(StepRecord(
                        step=step_num,
                        thought=decision.thought,
                        action=tool_name,
                        action_input=tool_args,
                        observation=skip_hint,
                    ))
                    engine.decision_provider.on_observation(tool_name, skip_hint, False)
                    continue

                engine._log(f"调用工具: {tool_name}")
                if tool_args:
                    engine._log(f"   参数: {json.dumps(tool_args, ensure_ascii=False)[:200]}")

                engine._emit(EventType.STEP_ACTION,
                            tool_name=tool_name,
                            args=json.dumps(tool_args, ensure_ascii=False)[:100])

                result = engine.tool_executor.execute_with_context(tool_name, tool_args)
                observation = result.to_observation()
                tool_success = result.success

                engine._log(f"   结果: {observation[:150]}")

                if "未知工具" in observation:
                    _hallucination = True
                    engine._log(f"⚠️ 检测到幻觉工具名: {tool_name}，不计入有效步骤")
                else:
                    _any_real_tool = True

                if not tool_success:
                    observation, consecutive_failures = engine.tool_executor.handle_tool_failure(
                        tool_name, result, observation, available_tools, current_stage,
                        consecutive_failures=consecutive_failures,
                        tool_fail_streak=tool_fail_streak,
                        error_type_streak=error_type_streak,
                        skipped_tools=skipped_tools,
                        ctx=ctx,
                    )
                else:
                    consecutive_failures = 0
                    tool_fail_streak.pop(tool_name, None)
                    engine.data_manager.save_stage_artifact(tool_name, result.data)

                step = StepRecord(
                    step=step_num,
                    thought=decision.thought,
                    action=tool_name,
                    action_input=tool_args,
                    observation=observation,
                )
                ctx.add_step(step)

                engine.memory.record_observation(
                    tool_name=tool_name,
                    result_summary=observation[:200],
                    success=tool_success,
                )

                if self.plan:
                    engine.stage_manager.update_plan_step(self.plan, tool_name, tool_success, observation[:100])

            if _any_real_tool:
                _hallucination = False
        else:
            _is_api_error = any(
                kw in (decision.thought or "")
                for kw in ["API 请求异常", "API 调用失败", "连接异常", "LLM API"]
            )
            if _is_api_error:
                engine._log(f"⚠️ API 错误: {decision.thought[:150]}")
                consecutive_failures += 1
                if consecutive_failures >= 3:
                    engine._log("⚠️ 连续3次API失败，终止执行")
                    ctx.errors.append(f"LLM API 连续失败: {decision.thought[:100]}")
                    return (True, consecutive_failures, tool_fail_streak, error_type_streak, skipped_tools, _hallucination)
                return (False, consecutive_failures, tool_fail_streak, error_type_streak, skipped_tools, _hallucination)

            engine._log(f"推理: {decision.thought[:200]}")
            ctx.add_step(StepRecord(step=step_num, thought=decision.thought))
            engine.memory.add_assistant_message(decision.thought[:200])

            idle_count = 0
            for s in reversed(ctx.steps[-5:]):
                if not s.action:
                    idle_count += 1
                else:
                    break
            if idle_count >= 3:
                engine._log("⚠️ 连续3步无工具调用，LLM 可能在空转，强制终止")
                ctx.errors.append("LLM 连续空转，无有效工具调用")
                return (True, consecutive_failures, tool_fail_streak, error_type_streak, skipped_tools, _hallucination)

        return (False, consecutive_failures, tool_fail_streak, error_type_streak, skipped_tools, _hallucination)

    # ─────────────────────────────────────────
    # LLM 直接驱动分支
    # ─────────────────────────────────────────

    def run_with_llm(
        self,
        step_num: int,
        current_stage: str,
        progress: dict,
        available_tools: list,
        available_tools_text: str,
        filtered_tools: list,
        memory_context: str,
        plan_context: str,
        consecutive_failures: int,
        consecutive_429: int,
        tool_fail_streak: dict,
        error_type_streak: dict,
        skipped_tools: set,
    ) -> Tuple[bool, int, int, dict, dict, set, Any]:
        """对应原 _run_with_llm()，完整逻辑"""
        engine = self.engine
        ctx = self.ctx

        react_prompt = self.prompt_mgr.build_react_prompt(
            task=self.task,
            step_count=step_num,
            max_steps=engine.config.max_steps,
            total_tokens=ctx.total_tokens,
            available_tools=available_tools_text,
            memory_context=memory_context,
            plan_context=plan_context,
            current_stage=current_stage,
            completed_stages=progress["completed_stages"],
            failed_stages=[],
            consecutive_errors=consecutive_failures,
            project_type=self.project_type,
            mock_mode=self.mock_mode,
            config_path=self.config_path,
            base_url=getattr(ctx.working_data, '_base_url', ''),
            frontend_url=getattr(ctx.working_data, '_frontend_url', ''),
        )

        messages = ctx.build_messages(self.system_msg, react_prompt, max_history=10)
        engine._log("推理中...")

        # 流式 / 非流式
        if engine.config.enable_streaming and engine.event_bus and hasattr(engine.llm, 'chat_stream'):
            def _on_stream_chunk(chunk):
                from ..llm.streaming import StreamChunk
                if chunk.content:
                    engine._emit(EventType.LLM_STREAM, content=chunk.content, chunk_index=chunk.chunk_index)
                if chunk.is_tool_call:
                    engine._emit(EventType.LLM_STREAM, tool_name=chunk.tool_name, is_tool=True)

            response = engine.llm.chat_stream(
                messages=messages,
                tools=filtered_tools if filtered_tools else None,
                temperature=None,
                max_tokens=None,
                on_chunk=_on_stream_chunk,
            )
        else:
            response = engine.llm.chat(
                messages=messages,
                tools=filtered_tools if filtered_tools else None,
            )

        ctx.total_tokens += response.total_tokens

        if response.finish_reason == "error":
            engine._log(f"LLM 调用失败: {response.content}")
            ctx.errors.append(f"LLM 错误: {response.content}")
            consecutive_failures += 1

            if any(kw in response.content for kw in ["429", "限频", "充值", "资源不足"]):
                consecutive_429 += 1
                if consecutive_429 >= 2:
                    engine._log("⚠️ 连续429错误，终止执行避免浪费")
                    return (True, consecutive_failures, consecutive_429,
                            tool_fail_streak, error_type_streak, skipped_tools, self.plan)
            else:
                consecutive_429 = 0

            if consecutive_failures >= 3:
                engine._log("连续3次LLM失败，终止执行")
                return (True, consecutive_failures, consecutive_429,
                        tool_fail_streak, error_type_streak, skipped_tools, self.plan)
            return (False, consecutive_failures, consecutive_429,
                    tool_fail_streak, error_type_streak, skipped_tools, self.plan)

        consecutive_failures = 0
        consecutive_429 = 0

        if response.has_tool_calls:
            tool_calls = response.tool_calls

            # v2.0.23: S5-S8 阶段并行执行
            if current_stage in ("S5", "S6", "S7", "S8") and len(tool_calls) > 1:
                engine._log(f"⚡ [并行执行] 检测到 {len(tool_calls)} 个工具调用，启用并行执行")
                parallel_results = engine.tool_executor.execute_tools_parallel(tool_calls, ctx)

                _any_real_tool = False
                for tc, result in parallel_results:
                    observation = result.to_observation()
                    tool_success = result.success

                    engine._log(f"   工具 {tc.name} 完成: {observation[:100]}")

                    if not tool_success:
                        observation, consecutive_failures = engine.tool_executor.handle_tool_failure(
                            tc.name, result, observation, available_tools, current_stage,
                            consecutive_failures=consecutive_failures,
                            tool_fail_streak=tool_fail_streak,
                            error_type_streak=error_type_streak,
                            skipped_tools=skipped_tools,
                            ctx=ctx,
                        )
                    else:
                        consecutive_failures = 0
                        tool_fail_streak.pop(tc.name, None)
                        engine.data_manager.save_stage_artifact(tc.name, result.data)
                        engine.data_manager.update_working_data(tc.name, result, ctx)

                    step = StepRecord(
                        step=step_num,
                        thought=response.content,
                        action=tc.name,
                        action_input=tc.arguments,
                        observation=observation,
                    )
                    ctx.add_step(step)

                    engine.memory.record_observation(
                        tool_name=tc.name,
                        result_summary=observation[:200],
                        success=tool_success,
                    )

                    if self.plan:
                        engine.stage_manager.update_plan_step(self.plan, tc.name, tool_success, observation[:100])

                    _any_real_tool = True

                if _any_real_tool:
                    _hallucination = False
            else:
                _hallucination = False
                for tc in tool_calls:
                    if tc.name in skipped_tools:
                        cur_stage_tools = STAGE_TOOL_MAP.get(current_stage, set())
                        all_stage_skipped = bool(cur_stage_tools) and cur_stage_tools.issubset(skipped_tools)
                        next_stage = ""
                        if current_stage in ALL_STAGES:
                            idx = ALL_STAGES.index(current_stage)
                            if idx + 1 < len(ALL_STAGES):
                                next_stage = ALL_STAGES[idx + 1]
                        if all_stage_skipped and next_stage:
                            skip_hint = (
                                f"[STAGE_SKIP] {current_stage} 阶段的所有工具均已因连续失败被跳过。"
                                f"请立即进入 {next_stage} 阶段。"
                            )
                        else:
                            skip_hint = f"[SKIP] 工具 {tc.name} 因连续失败已被跳过，请调用其他工具。"

                        engine._log(f"⚡ 工具 {tc.name} 已被跳过（连续失败），注入提示引导 LLM 换策略")
                        ctx.add_step(StepRecord(
                            step=step_num,
                            thought=response.content,
                            action=tc.name,
                            action_input=tc.arguments,
                            observation=skip_hint,
                        ))
                        continue

                    engine._log(f"调用工具: {tc.name}")
                    if tc.arguments:
                        engine._log(f"   参数: {json.dumps(tc.arguments, ensure_ascii=False)[:200]}")

                    engine._emit(EventType.STEP_ACTION,
                                tool_name=tc.name,
                                args=json.dumps(tc.arguments, ensure_ascii=False)[:100])

                    result = engine.tool_executor.execute_with_context(tc.name, tc.arguments)
                    observation = result.to_observation()
                    tool_success = result.success

                    engine._log(f"   结果: {observation[:150]}")

                    if not tool_success:
                        observation, consecutive_failures = engine.tool_executor.handle_tool_failure(
                            tc.name, result, observation, available_tools, current_stage,
                            consecutive_failures=consecutive_failures,
                            tool_fail_streak=tool_fail_streak,
                            error_type_streak=error_type_streak,
                            skipped_tools=skipped_tools,
                            ctx=ctx,
                        )
                    else:
                        consecutive_failures = 0
                        tool_fail_streak.pop(tc.name, None)
                        engine.data_manager.save_stage_artifact(tc.name, result.data)
                        engine.data_manager.update_working_data(tc.name, result, ctx)

                    step = StepRecord(
                        step=step_num,
                        thought=response.content,
                        action=tc.name,
                        action_input=tc.arguments,
                        observation=observation,
                    )
                    ctx.add_step(step)

                    engine.memory.record_observation(
                        tool_name=tc.name,
                        result_summary=observation[:200],
                        success=tool_success,
                    )

                    if self.plan:
                        engine.stage_manager.update_plan_step(self.plan, tc.name, tool_success, observation[:100])
                        if engine.planner.should_replan(tc.name, tool_success, observation):
                            engine._log("触发重新规划...")
                            self.plan = engine.planner.replan(
                                reason=f"工具 {tc.name} 执行{'失败' if not tool_success else '异常'}",
                                failed_step=engine.stage_manager.find_plan_step(self.plan, tc.name),
                            )
                            if self.plan:
                                engine._log(f"重新规划完成: {self.plan.total_steps} 步")

                    _any_real_tool = True

                if _any_real_tool:
                    _hallucination = False
        else:
            content = response.content.strip()
            if not content:
                engine._log("LLM 返回空内容，继续...")
                return (False, consecutive_failures, consecutive_429,
                        tool_fail_streak, error_type_streak, skipped_tools, self.plan)

            engine.memory.add_assistant_message(content[:200])

            if engine.stage_manager.is_task_complete(content, ctx):
                engine._log("任务完成！")
                ctx.add_step(StepRecord(step=step_num, thought=content))
                return (True, consecutive_failures, consecutive_429,
                        tool_fail_streak, error_type_streak, skipped_tools, self.plan)
            else:
                ctx.add_step(StepRecord(step=step_num, thought=content))
                engine._log(f"推理: {content[:200]}")

            idle_count = 0
            for s in reversed(ctx.steps[-5:]):
                if not s.action:
                    idle_count += 1
                else:
                    break
            if idle_count >= 3:
                engine._log("⚠️ 连续3步无工具调用，LLM 可能在空转，强制终止")
                ctx.errors.append("LLM 连续空转，无有效工具调用")
                return (True, consecutive_failures, consecutive_429,
                        tool_fail_streak, error_type_streak, skipped_tools, self.plan)

        return (False, consecutive_failures, consecutive_429,
                tool_fail_streak, error_type_streak, skipped_tools, self.plan)
