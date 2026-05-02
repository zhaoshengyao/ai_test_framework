"""
命令处理器
===========
处理交互式 CLI 中的内置命令
"""

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .repl import InteractiveCLI


class CommandHandler:
    """
    命令处理器
    
    支持的命令：
    - /help       显示帮助
    - /status     查看当前状态
    - /plan       查看执行计划
    - /skip       跳过当前步骤
    - /pause      暂停执行
    - /resume     恢复执行
    - /redo       重做上一步
    - /config     查看配置
    - /memory     查看记忆状态
    - /tools      列出可用工具
    - /stages     查看阶段进度
    - /quit       退出
    """

    # 命令帮助文本
    HELP_TEXT = """
╔══════════════════════════════════════════════════════════╗
║  内置命令                                                ║
╠══════════════════════════════════════════════════════════╣
║  /help        显示此帮助                                 ║
║  /status      查看当前执行状态                           ║
║  /plan        查看执行计划与进度                         ║
║  /skip        跳过当前/下一个步骤                        ║
║  /pause       暂停自动执行                               ║
║  /resume      恢复自动执行                               ║
║  /redo        重做上一步骤                               ║
║  /config      查看当前配置                               ║
║  /memory      查看记忆系统状态                           ║
║  /tools       列出所有可用工具                           ║
║  /stages      查看S1-S10阶段进度                         ║
║  /quit        退出交互模式                               ║
╠══════════════════════════════════════════════════════════╣
║  也可以直接输入自然语言任务描述来启动测试               ║
╚══════════════════════════════════════════════════════════╝
"""

    def __init__(self, cli: "InteractiveCLI"):
        self.cli = cli

        # 命令映射表
        self._commands = {
            "help": self._cmd_help,
            "h": self._cmd_help,
            "?": self._cmd_help,
            "status": self._cmd_status,
            "s": self._cmd_status,
            "plan": self._cmd_plan,
            "p": self._cmd_plan,
            "skip": self._cmd_skip,
            "pause": self._cmd_pause,
            "resume": self._cmd_resume,
            "redo": self._cmd_redo,
            "config": self._cmd_config,
            "memory": self._cmd_memory,
            "mem": self._cmd_memory,
            "tools": self._cmd_tools,
            "t": self._cmd_tools,
            "stages": self._cmd_stages,
            "quit": self._cmd_quit,
            "q": self._cmd_quit,
            "exit": self._cmd_quit,
        }

    def handle(self, cmd: str, args: str = ""):
        """处理命令"""
        # 去掉 / 前缀
        cmd = cmd.lstrip("/")
        
        handler = self._commands.get(cmd)
        if handler:
            handler(args)
        else:
            print(f"[?] 未知命令: /{cmd}，输入 /help 查看帮助")

    # ========== 命令实现 ==========

    def _cmd_help(self, args: str):
        """显示帮助"""
        print(self.HELP_TEXT)

    def _cmd_status(self, args: str):
        """查看当前状态"""
        status = self.cli.current_status
        
        print("\n[STAT] 当前状态")
        print("─" * 40)
        print(f"  运行中: {'是' if status['running'] else '否'}")
        print(f"  已暂停: {'是' if status['paused'] else '否'}")
        print(f"  当前步骤: {status['current_step']}")
        print(f"  有计划: {'是' if status['has_plan'] else '否'}")
        print(f"  计划进度: {status['plan_progress']}")
        
        if status["memory_summary"]:
            mem = status["memory_summary"]
            st = mem.get("short_term", {})
            lt = mem.get("long_term", {})
            wm = mem.get("working", {})
            print(f"  短期记忆: {st.get('total', 0)} 条")
            print(f"  长期记忆: {lt.get('total', 0)} 条")
            print(f"  工作记忆: {len(wm.get('data_keys', []))} 个数据键")

    def _cmd_plan(self, args: str):
        """查看执行计划"""
        plan = self.cli._plan
        
        if not plan:
            print("[PLAN] 尚未生成执行计划")
            print("  提示：输入任务描述后，系统会自动规划")
            return
        
        print(f"\n[PLAN] 执行计划 ({plan.strategy} 策略)")
        print("─" * 50)
        print(plan.get_progress_text())
        print(f"\n  进度: {plan.completed_steps}/{plan.total_steps} 已完成")
        
        if plan.failed_steps > 0:
            print(f"  [WARN] 失败: {plan.failed_steps} 步")
        
        next_step = plan.next_step
        if next_step:
            print(f"  ▶ 下一步: {next_step.description} ({next_step.tool})")
        else:
            print("  [OK] 计划已全部完成")

    def _cmd_skip(self, args: str):
        """跳过当前步骤"""
        plan = self.cli._plan
        if not plan:
            print("[ERR] 没有活动的执行计划")
            return
        
        next_step = plan.next_step
        if next_step:
            next_step.status = "skipped"
            print(f"[SKIP] 已跳过: {next_step.description} ({next_step.tool})")
            
            # 显示新的下一步
            new_next = plan.next_step
            if new_next:
                print(f"  ▶ 下一步: {new_next.description} ({new_next.tool})")
        else:
            print("[ERR] 没有可跳过的步骤")

    def _cmd_pause(self, args: str):
        """暂停执行"""
        self.cli._paused = True
        self.cli._pause_event.clear()
        print("[PAUSE] 执行已暂停，输入 /resume 恢复")

    def _cmd_resume(self, args: str):
        """恢复执行"""
        self.cli._paused = False
        self.cli._pause_event.set()
        print("▶ 执行已恢复")

    def _cmd_redo(self, args: str):
        """重做上一步"""
        ctx = self.cli._context
        if not ctx or not ctx.steps:
            print("[ERR] 没有可重做的步骤")
            return
        
        last_step = ctx.steps[-1]
        if last_step.action:
            print(f"[REDO] 重做: {last_step.action}")
            result = self.cli.registry.execute(last_step.action, **last_step.action_input)
            if result.success:
                print(f"  [OK] 重做成功: {result.to_observation()[:100]}")
            else:
                print(f"  [ERR] 重做失败: {result.error}")
        else:
            print("[ERR] 上一步不是工具调用，无法重做")

    def _cmd_config(self, args: str):
        """查看配置"""
        cfg = self.cli.config
        
        print("\n[CFG] 当前配置")
        print("─" * 40)
        print(f"  最大步骤: {cfg.max_steps}")
        print(f"  Token 预算: {cfg.max_tokens_budget}")
        print(f"  失败重试: {cfg.retry_on_error}")
        print(f"  规划器: {'启用' if cfg.enable_planner else '禁用'}")
        print(f"  记忆系统: {'启用' if cfg.enable_memory else '禁用'}")
        print(f"  先规划: {'是' if cfg.plan_first else '否'}")
        print(f"  LLM: {self.cli.llm.config.provider}/{self.cli.llm.config.model}")
        print(f"  配置文件: {self.cli.config_path or '无'}")
        print(f"  项目类型: {self.cli.project_type or '未指定'}")
        print(f"  模拟模式: {'是' if self.cli.mock_mode else '否'}")

    def _cmd_memory(self, args: str):
        """查看记忆状态"""
        if not self.cli.config.enable_memory:
            print("[ERR] 记忆系统未启用")
            return
        
        mem = self.cli.engine.memory
        summary = mem.get_summary()
        
        print("\n[MEM] 记忆系统状态")
        print("─" * 40)
        
        # 短期记忆
        st = summary.get("short_term", {})
        print(f"  短期记忆: {st.get('total', 0)} 条")
        if st.get("by_type"):
            for type_name, count in st["by_type"].items():
                print(f"    - {type_name}: {count}")
        
        # 长期记忆
        lt = summary.get("long_term", {})
        print(f"  长期记忆: {lt.get('total', 0)} 条")
        if lt.get("by_type"):
            for type_name, count in lt["by_type"].items():
                print(f"    - {type_name}: {count}")
        
        # 工作记忆
        wm = summary.get("working", {})
        print(f"  工作记忆:")
        print(f"    - 数据键: {len(wm.get('data_keys', []))}")
        print(f"    - 待办: {wm.get('todo_count', 0)}")
        print(f"    - 阶段: {wm.get('stage_count', 0)}")
        
        # 最近错误
        recent_errors = mem.short_term.get_recent_errors(limit=3)
        if recent_errors:
            print(f"\n  [WARN] 最近错误:")
            for err in recent_errors:
                print(f"    - {err.content[:80]}")

    def _cmd_tools(self, args: str):
        """列出可用工具"""
        tools = self.cli.registry.get_all_functions()
        
        print(f"\n[TOOLS] 可用工具 ({len(tools)} 个)")
        print("─" * 50)
        
        # 按阶段分组
        stages = {
            "S1 需求分析": ["parse_config", "extract_requirements", "classify_project", "configure_weights", "analyze_changes"],
            "S2 测试规划": ["generate_strategy", "trim_scope", "rank_priorities", "estimate_resources"],
            "S3 用例生成": ["parse_openapi", "generate_api_cases", "generate_ui_cases", "generate_perf_cases", "generate_security_cases", "validate_cases"],
            "S4 环境准备": ["check_connectivity", "prebuild_auth", "check_health"],
            "S5 UI测试": ["locate_element", "heal_locator", "execute_ui_tests"],
            "S6 接口测试": ["build_request", "execute_api_tests", "evaluate_assertions", "manage_auth"],
            "S7 性能测试": ["generate_jmx", "run_performance", "analyze_stability", "analyze_bottleneck"],
            "S8 安全测试": ["run_security_scan", "detect_business_vulns", "filter_false_positives", "build_attack_chains"],
            "S9 评估决策": ["aggregate_results", "evaluate_quality", "assess_risk", "decide_release"],
            "S10 报告": ["assemble_report", "generate_docx", "generate_html", "generate_dashboard", "save_knowledge"],
            "额外工具": ["ask_user", "analyze_error", "adjust_strategy", "summarize_progress"],
        }
        
        tool_names = {t["function"]["name"] for t in tools}
        
        for stage_name, stage_tools in stages.items():
            available = [t for t in stage_tools if t in tool_names]
            if available:
                print(f"\n  {stage_name}:")
                for t in available:
                    # 找到描述
                    desc = ""
                    for tf in tools:
                        if tf["function"]["name"] == t:
                            desc = tf["function"]["description"][:50]
                            break
                    print(f"    - {t}: {desc}")

    def _cmd_stages(self, args: str):
        """查看阶段进度"""
        ctx = self.cli._context
        if not ctx:
            print("[PLAN] 尚未开始执行")
            return
        
        wd = ctx.working_data
        
        print("\n[STAT] 阶段进度")
        print("─" * 40)
        
        stage_names = {
            "S1": "需求分析", "S2": "测试规划", "S3": "用例生成",
            "S4": "环境准备", "S5": "UI测试", "S6": "接口测试",
            "S7": "性能测试", "S8": "安全测试", "S9": "评估决策",
            "S10": "报告生成",
        }
        
        for stage, name in stage_names.items():
            completed = wd.is_stage_completed(stage.lower())
            data = wd.get_stage_data(stage.lower())
            
            icon = "[OK]" if completed else "[ ]"
            data_count = len(data) if data else 0
            print(f"  {icon} {stage} {name}: {'完成' if completed else '未开始'} ({data_count} 数据项)")
        
        # 总体进度
        total = len(stage_names)
        done = sum(1 for s in stage_names if wd.is_stage_completed(s.lower()))
        bar_len = 30
        filled = int(bar_len * done / total) if total > 0 else 0
        bar = "█" * filled + "░" * (bar_len - filled)
        print(f"\n  总进度: [{bar}] {done}/{total}")

    def _cmd_quit(self, args: str):
        """退出"""
        if self.cli._context and self.cli._running:
            confirm = input("[WARN] 任务正在执行中，确认退出？[y/N] ").strip().lower()
            if confirm != "y":
                return
        
        self.cli.stop()
        print("Bye!")
