"""
进度展示模块
============
为交互式 CLI 提供美观的进度展示

支持：
- 执行计划可视化
- 步骤执行进度
- 阶段状态面板
- 最终结果摘要
"""

from typing import Optional

from ..planner.planner import Plan, PlanStep
from ..engine import AgentResult


class ProgressDisplay:
    """进度展示器"""

    # 阶段中文名映射
    STAGE_NAMES = {
        "S1": "需求分析",
        "S2": "测试规划",
        "S3": "用例生成",
        "S4": "环境准备",
        "S5": "UI测试",
        "S6": "接口测试",
        "S7": "性能测试",
        "S8": "安全测试",
        "S9": "评估决策",
        "S10": "报告生成",
    }

    # 步骤状态图标
    STATUS_ICONS = {
        "pending": "[ ]",
        "running": "[>]",
        "completed": "[OK]",
        "failed": "[X]",
        "skipped": "[-]",
    }

    def display_plan(self, plan: Plan):
        """展示执行计划"""
        print(f"\n[PLAN] 执行计划 ({plan.strategy} 策略, {plan.total_steps} 步)")
        print("┌" + "─" * 58 + "┐")
        
        current_stage = ""
        for step in plan.steps:
            # 阶段分隔
            if step.stage != current_stage:
                current_stage = step.stage
                stage_name = self.STAGE_NAMES.get(current_stage, current_stage)
                print(f"│ [DIR] {current_stage} {stage_name}" + " " * (53 - len(current_stage) - len(stage_name)) + "│")
            
            icon = self.STATUS_ICONS.get(step.status, "⬜")
            tool_hint = f"→ {step.tool}" if step.tool else ""
            condition = f" [条件: {step.condition}]" if step.condition else ""
            
            line = f"│   {icon} {step.id}: {step.description}"
            if tool_hint:
                line += f" {tool_hint}"
            
            # 截断过长行
            if len(line) > 57:
                line = line[:54] + "..."
            line += " " * max(0, 59 - len(line)) + "│"
            print(line)
        
        print("└" + "─" * 58 + "┘")

    def display_step(self, step_num: int, tool_name: str, arguments: dict, max_steps: int):
        """展示当前执行的步骤"""
        # 进度条
        progress = step_num / max_steps
        bar_len = 20
        filled = int(bar_len * progress)
        bar = "█" * filled + "░" * (bar_len - filled)
        
        print(f"\n┌─ 步骤 {step_num}/{max_steps} [{bar}] {progress:.0%} ─┐")
        print(f"| [TOOL] 工具: {tool_name}")
        
        if arguments:
            import json
            args_str = json.dumps(arguments, ensure_ascii=False)
            if len(args_str) > 100:
                args_str = args_str[:97] + "..."
            print(f"| [IN] 参数: {args_str}")
        
        print(f"└{'─' * 50}┘")

    def display_observation(self, tool_name: str, observation: str, success: bool):
        """展示工具执行结果"""
        icon = "[OK]" if success else "[FAIL]"
        
        # 截断过长输出
        obs_lines = observation.split("\n")
        display_lines = obs_lines[:5]
        if len(obs_lines) > 5:
            display_lines.append(f"  ... (共 {len(obs_lines)} 行)")
        
        obs_text = "\n".join(display_lines)
        if len(obs_text) > 300:
            obs_text = obs_text[:297] + "..."
        
        print(f"  {icon} {tool_name}: {obs_text}")

    def display_plan_progress(self, plan: Plan):
        """展示计划进度（简版）"""
        completed = plan.completed_steps
        total = plan.total_steps
        
        # 只显示一行简短进度
        bar_len = 20
        filled = int(bar_len * completed / total) if total > 0 else 0
        bar = "█" * filled + "░" * (bar_len - filled)
        
        print(f"  [PROG] 计划进度: [{bar}] {completed}/{total}")

    def display_result(self, result: AgentResult):
        """展示最终执行结果"""
        # 状态图标
        status_icon = "[OK]" if result.success else "[WARN]"
        status_text = "执行完成" if result.success else "执行结束（有异常）"
        
        print("\n")
        print("╔" + "═" * 58 + "╗")
        print(f"║  {status_icon} {status_text}" + " " * (55 - len(status_text)) + "║")
        print("╠" + "═" + "╦" + "═" * 56 + "╣")
        
        # 基本信息
        info_lines = [
            f"  总步骤: {len(result.steps)}",
            f"  Token: {result.total_tokens}",
            f"  耗时: {result.duration_seconds:.1f}s",
        ]
        
        for line in info_lines:
            print(f"║ {line}" + " " * (57 - len(line)) + "║")
        
        # 阶段完成情况
        if result.working_data:
            print("╠" + "═" + "╬" + "═" * 56 + "╣")
            print("|  [STAT] 阶段完成情况" + " " * 37 + "|")
            
            wd = result.working_data
            for stage in ["s1", "s2", "s3", "s4", "s5", "s6", "s7", "s8", "s9", "s10"]:
                stage_upper = stage.upper()
                stage_name = self.STAGE_NAMES.get(stage_upper, stage_upper)
                completed = wd.is_stage_completed(stage)
                icon = "[OK]" if completed else "[ ]"
                line = f"  {icon} {stage_upper} {stage_name}"
                print(f"║ {line}" + " " * (57 - len(line)) + "║")
        
        # 计划信息
        if result.plan:
            print("╠" + "═" + "╬" + "═" * 56 + "╣")
            strategy = result.plan.get("strategy", "")
            steps = result.plan.get("steps", [])
            completed_count = sum(1 for s in steps if s.get("status") == "completed")
            line = f"  [PLAN] 计划: {strategy} 策略, {completed_count}/{len(steps)} 步完成"
            print(f"║ {line}" + " " * (57 - len(line)) + "║")
        
        # 记忆信息
        if result.memory_summary:
            st = result.memory_summary.get("short_term", {})
            lt = result.memory_summary.get("long_term", {})
            line = f"  [MEM] 记忆: 短期 {st.get('total', 0)} 条, 长期 {lt.get('total', 0)} 条"
            print(f"║ {line}" + " " * (57 - len(line)) + "║")
        
        # 报告文件
        if result.working_data and result.working_data.report_files:
            print("╠" + "═" + "╬" + "═" * 56 + "╣")
            print("|  [FILE] 报告文件" + " " * 41 + "|")
            for fmt, path in result.working_data.report_files.items():
                line = f"  [{fmt.upper()}] {path}"
                if len(line) > 55:
                    line = line[:52] + "..."
                print(f"║ {line}" + " " * (57 - len(line)) + "║")
        
        # 错误
        if result.error:
            print("╠" + "═" + "╬" + "═" * 56 + "╣")
            error_text = result.error[:80]
            line = f"  [ERR] 错误: {error_text}"
            if len(line) > 55:
                line = line[:52] + "..."
            print(f"║ {line}" + " " * (57 - len(line)) + "║")
        
        print("╚" + "═" * 58 + "╝")

    def display_error(self, message: str):
        """展示错误信息"""
        print(f"\n[ERR] {message}")

    def display_info(self, message: str):
        """展示提示信息"""
        print(f"[TIP] {message}")

    def display_stage_transition(self, from_stage: str, to_stage: str):
        """展示阶段转换"""
        from_name = self.STAGE_NAMES.get(from_stage, from_stage)
        to_name = self.STAGE_NAMES.get(to_stage, to_stage)
        print(f"\n{'─' * 50}")
        print(f"  [SWITCH] 阶段转换: {from_stage} {from_name} -> {to_stage} {to_name}")
        print(f"{'─' * 50}")
