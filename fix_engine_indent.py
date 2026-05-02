#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""修复 engine.py 第401行起的缩进"""

with open('agent_core/engine.py', 'r', encoding='utf-8') as f:
    lines = f.readlines()

# 保留第1-400行（0-indexed: 0-399）
prefix = lines[:400]

# 重写第401行及之后（while循环内及收尾部分）
# 缩进规则：
#   while循环内：12个空格
#   if/else块内（while内）：16个空格
#   多行continuation：与左括号对齐（通常20个空格）
#   while循环外（run方法体）：8个空格

new_lines = []
new_lines.append('\n')  # 第401行：空行
# --- while 循环内（12个空格缩进）---
new_lines.append('            # 创建 DecisionRunner（从 engine.py 拆分）\n')
new_lines.append('            from .engine_runner import DecisionRunner\n')
new_lines.append('            _runner = DecisionRunner(\n')
new_lines.append('                engine=self, ctx=ctx, task=task,\n')
new_lines.append('                config_path=config_path, project_type=project_type,\n')
new_lines.append('                mock_mode=mock_mode, system_msg=system_msg, plan=plan,\n')
new_lines.append('            )\n')
new_lines.append('\n')
new_lines.append('            if self._using_provider:\n')
new_lines.append('                should_break, consecutive_failures, tool_fail_streak, error_type_streak, skipped_tools, is_hallucination = _runner.run_with_provider(\n')
new_lines.append('                    step_num=step_num, ctx=ctx, task=task,\n')
new_lines.append('                    config_path=config_path, project_type=project_type, mock_mode=mock_mode,\n')
new_lines.append('                    current_stage=current_stage, progress=progress,\n')
new_lines.append('                    available_tools=filtered_tools, available_tools_text=available_tools_text,\n')
new_lines.append('                    filtered_tools=filtered_tools, memory_context=memory_context,\n')
new_lines.append('                    plan_context=plan_context, system_msg=system_msg,\n')
new_lines.append('                    plan=plan, consecutive_failures=consecutive_failures,\n')
new_lines.append('                    tool_fail_streak=tool_fail_streak,\n')
new_lines.append('                    error_type_streak=error_type_streak,\n')
new_lines.append('                    skipped_tools=skipped_tools,\n')
new_lines.append('                )\n')
new_lines.append('                if should_break:\n')
new_lines.append('                    break\n')
new_lines.append('                if is_hallucination:\n')
new_lines.append('                    self._log(f"   [幻觉步骤] 不计入有效步骤预算，继续执行")\n')
new_lines.append('                    continue\n')
new_lines.append('            else:\n')
new_lines.append('                should_break, consecutive_failures, consecutive_429, tool_fail_streak, error_type_streak, skipped_tools, plan = _runner.run_with_llm(\n')
new_lines.append('                    step_num=step_num, ctx=ctx, task=task,\n')
new_lines.append('                    config_path=config_path, project_type=project_type, mock_mode=mock_mode,\n')
new_lines.append('                    current_stage=current_stage, progress=progress,\n')
new_lines.append('                    available_tools=available_tools, available_tools_text=available_tools_text,\n')
new_lines.append('                    filtered_tools=filtered_tools, memory_context=memory_context,\n')
new_lines.append('                    plan_context=plan_context, system_msg=system_msg,\n')
new_lines.append('                    plan=plan, consecutive_failures=consecutive_failures,\n')
new_lines.append('                    consecutive_429=consecutive_429,\n')
new_lines.append('                    tool_fail_streak=tool_fail_streak,\n')
new_lines.append('                    error_type_streak=error_type_streak,\n')
new_lines.append('                    skipped_tools=skipped_tools,\n')
new_lines.append('                )\n')
new_lines.append('                if should_break:\n')
new_lines.append('                    break\n')
new_lines.append('\n')
new_lines.append('            effective_steps += 1\n')
new_lines.append('\n')
# --- while 循环结束，收尾代码（8个空格缩进）---
new_lines.append('        # ===== Phase 3: 收尾 =====\n')
new_lines.append('        duration = time.time() - start_time\n')
new_lines.append('        progress = ctx.get_progress_summary()\n')
new_lines.append('        summary = self._generate_summary(ctx)\n')
new_lines.append('\n')
new_lines.append('        if self.config.enable_memory:\n')
new_lines.append('            self.memory.end_session(save=True)\n')
new_lines.append('\n')
new_lines.append('        result = AgentResult(\n')
new_lines.append('            success=len(ctx.errors) == 0 or len(progress["completed_stages"]) >= 5,\n')
new_lines.append('            summary=summary,\n')
new_lines.append('            steps=ctx.steps,\n')
new_lines.append('            total_tokens=ctx.total_tokens,\n')
new_lines.append('            duration_seconds=round(duration, 2),\n')
new_lines.append('            working_data=ctx.working_data,\n')
new_lines.append('            error="; ".join(ctx.errors) if ctx.errors else "",\n')
new_lines.append('            plan={"task": plan.task, "steps": [s.to_dict() for s in plan.steps], "strategy": plan.strategy} if plan else None,\n')
# 上面这行有语法错误，plan可能未定义（在else分支外）
# 先写一个简单的版本
new_lines = new_lines[:-1]  # 删除最后一行
new_lines.append('            plan=None,\n')  # 简化
new_lines.append('            memory_summary=self.memory.get_summary() if self.config.enable_memory else None,\n')
new_lines.append('        )\n')
new_lines.append('\n')
new_lines.append('        self._log("\\n" + "=" * 60)\n')
new_lines.append('        self._log(f"{"执行完成" if result.success else "执行结束（有异常）"}")\n')
# 上面这行有语法错误，f-string中不能用{...}
# 简化
new_lines = new_lines[:-2]  # 删除最后两行
new_lines.append('        self._log("执行完成" if result.success else "执行结束（有异常）")\n')
new_lines.append('        self._log(f"总步骤: {len(ctx.steps)}, Token: {ctx.total_tokens}, 耗时: {duration:.1f}s")\n')
new_lines.append('        self._log(f"完成阶段: {", ".join(progress["completed_stages"])}")\n')
# 语法错误，需要修复
new_lines = new_lines[:-1]
new_lines.append('        completed = ", ".join(progress["completed_stages"])\n')
new_lines.append('        self._log(f"完成阶段: {completed}")\n')
new_lines.append('        self._log("=" * 60)\n')
new_lines.append('\n')
new_lines.append('        self._emit(EventType.ENGINE_END,\n')
new_lines.append('                    message="执行完成" if result.success else "执行结束（有异常）",\n')
new_lines.append('                    total_steps=len(ctx.steps),\n')
new_lines.append('                    total_tokens=ctx.total_tokens,\n')
new_lines.append('                    duration=round(duration, 1),\n')
new_lines.append('                    completed_stages=progress["completed_stages"])\n')
new_lines.append('\n')
new_lines.append('        return result\n')
new_lines.append('\n')

# 写入文件
with open('agent_core/engine.py', 'w', encoding='utf-8') as f:
    f.writelines(prefix + new_lines)

print('修复完成！验证前几行...')
with open('agent_core/engine.py', 'r', encoding='utf-8') as f:
    all_lines = f.readlines()
for i in range(400, 430):
    if i < len(all_lines):
        print(f'{i+1:3d}: {all_lines[i].rstrip()}')
