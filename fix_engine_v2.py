#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""修复 engine.py 第401行起的缩进（正确版本）"""

with open('agent_core/engine.py', 'r', encoding='utf-8') as f:
    lines = f.readlines()

# 保留第1-400行（0-indexed: 0-399）
prefix = lines[:400]

# 重写第401行及之后（while循环内及收尾部分）
# 缩进规则：
#   run() 方法体: 8个空格
#   while 循环体: 12个空格
#   if/else 块内（while内）: 16个空格
#   多行 continuation: 20个空格（与左括号对齐）

new_block = []
new_block.append('\n')  # 第401行：空行

# --- while 循环内（12个空格缩进）---
new_block.append('            # 创建 DecisionRunner（从 engine.py 拆分）\n')
new_block.append('            from .engine_runner import DecisionRunner\n')
new_block.append('            _runner = DecisionRunner(\n')
new_block.append('                engine=self, ctx=ctx, task=task,\n')
new_block.append('                config_path=config_path, project_type=project_type,\n')
new_block.append('                mock_mode=mock_mode, system_msg=system_msg, plan=plan,\n')
new_block.append('            )\n')
new_block.append('\n')
new_block.append('            if self._using_provider:\n')
new_block.append('                should_break, consecutive_failures, tool_fail_streak, error_type_streak, skipped_tools, is_hallucination = _runner.run_with_provider(\n')
new_block.append('                    step_num=step_num, ctx=ctx, task=task,\n')
new_block.append('                    config_path=config_path, project_type=project_type, mock_mode=mock_mode,\n')
new_block.append('                    current_stage=current_stage, progress=progress,\n')
new_block.append('                    available_tools=filtered_tools, available_tools_text=available_tools_text,\n')
new_block.append('                    filtered_tools=filtered_tools, memory_context=memory_context,\n')
new_block.append('                    plan_context=plan_context, system_msg=system_msg,\n')
new_block.append('                    plan=plan, consecutive_failures=consecutive_failures,\n')
new_block.append('                    tool_fail_streak=tool_fail_streak,\n')
new_block.append('                    error_type_streak=error_type_streak,\n')
new_block.append('                    skipped_tools=skipped_tools,\n')
new_block.append('                )\n')
new_block.append('                if should_break:\n')
new_block.append('                    break\n')
new_block.append('                if is_hallucination:\n')
new_block.append('                    self._log("   [幻觉步骤] 不计入有效步骤预算，继续执行")\n')
new_block.append('                    continue\n')
new_block.append('            else:\n')
new_block.append('                should_break, consecutive_failures, consecutive_429, tool_fail_streak, error_type_streak, skipped_tools, plan = _runner.run_with_llm(\n')
new_block.append('                    step_num=step_num, ctx=ctx, task=task,\n')
new_block.append('                    config_path=config_path, project_type=project_type, mock_mode=mock_mode,\n')
new_block.append('                    current_stage=current_stage, progress=progress,\n')
new_block.append('                    available_tools=available_tools, available_tools_text=available_tools_text,\n')
new_block.append('                    filtered_tools=filtered_tools, memory_context=memory_context,\n')
new_block.append('                    plan_context=plan_context, system_msg=system_msg,\n')
new_block.append('                    plan=plan, consecutive_failures=consecutive_failures,\n')
new_block.append('                    consecutive_429=consecutive_429,\n')
new_block.append('                    tool_fail_streak=tool_fail_streak,\n')
new_block.append('                    error_type_streak=error_type_streak,\n')
new_block.append('                    skipped_tools=skipped_tools,\n')
new_block.append('                )\n')
new_block.append('                if should_break:\n')
new_block.append('                    break\n')
new_block.append('\n')
new_block.append('            effective_steps += 1\n')
new_block.append('\n')

# --- while 循环结束，收尾代码（8个空格缩进，run方法体内）---
new_block.append('        # ===== Phase 3: 收尾 =====\n')
new_block.append('        duration = time.time() - start_time\n')
new_block.append('        progress = ctx.get_progress_summary()\n')
new_block.append('        summary = self._generate_summary(ctx)\n')
new_block.append('\n')
new_block.append('        if self.config.enable_memory:\n')
new_block.append('            self.memory.end_session(save=True)\n')
new_block.append('\n')

# AgentResult - 多行语句，与左括号对齐（12个空格）
new_block.append('        result = AgentResult(\n')
new_block.append('            success=len(ctx.errors) == 0 or len(progress["completed_stages"]) >= 5,\n')
new_block.append('            summary=summary,\n')
new_block.append('            steps=ctx.steps,\n')
new_block.append('            total_tokens=ctx.total_tokens,\n')
new_block.append('            duration_seconds=round(duration, 2),\n')
new_block.append('            working_data=ctx.working_data,\n')
# 注意：plan 变量可能未定义（只在 else 分支内），这里用 None 或条件表达式
new_block.append('            error="; ".join(ctx.errors) if ctx.errors else "",\n')
new_block.append('            plan=None,\n')  # 简化：不传递 plan
new_block.append('            memory_summary=self.memory.get_summary() if self.config.enable_memory else None,\n')
new_block.append('        )\n')
new_block.append('\n')

# 日志输出
new_block.append('        self._log("\\n" + "=" * 60)\n')
# f-string 不能用 { ... } 嵌套，用条件表达式
new_block.append('        status_msg = "执行完成" if result.success else "执行结束（有异常）"\n')
new_block.append('        self._log(status_msg)\n')
new_block.append('        self._log(f"总步骤: {len(ctx.steps)}, Token: {ctx.total_tokens}, 耗时: {duration:.1f}s")\n')
new_block.append('        completed = ", ".join(progress["completed_stages"])\n')
new_block.append('        self._log(f"完成阶段: {completed}")\n')
new_block.append('        self._log("=" * 60)\n')
new_block.append('\n')

# _emit 调用（多行 continuation，12个空格）
new_block.append('        self._emit(\n')
new_block.append('            EventType.ENGINE_END,\n')
new_block.append('            message="执行完成" if result.success else "执行结束（有异常）",\n')
new_block.append('            total_steps=len(ctx.steps),\n')
new_block.append('            total_tokens=ctx.total_tokens,\n')
new_block.append('            duration=round(duration, 1),\n')
new_block.append('            completed_stages=progress["completed_stages"],\n')
new_block.append('        )\n')
new_block.append('\n')
new_block.append('        return result\n')

# 写入文件
with open('agent_core/engine.py', 'w', encoding='utf-8') as f:
    f.writelines(prefix + new_block)

print('修复完成！验证语法...')
import subprocess
result = subprocess.run(
    ['python', '-m', 'py_compile', 'agent_core/engine.py'],
    capture_output=True, text=True
)
if result.returncode == 0:
    print('✅ 语法检查通过！')
else:
    print('❌ 仍有错误：')
    print(result.stderr)
