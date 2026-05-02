#!/usr/bin/env python3
"""
P3 验证: 交互式 CLI + 三模式入口
=================================
验证项：
1. CLI 模块导入
2. InteractiveCLI 创建
3. CommandHandler 命令处理
4. ProgressDisplay 进度展示
5. main.py 三模式入口
6. 端到端交互式执行（模拟）
"""

import sys
import io
import tempfile
import logging

# 关闭 logging 控制台输出
logging.disable(logging.CRITICAL)

# Windows 编码修复
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', line_buffering=True)
sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8', line_buffering=True)

sys.path.insert(0, '.')

passed = 0
failed = 0
errors = []

def check(name, condition, detail=""):
    global passed, failed
    if condition:
        passed += 1
        print(f"  [OK] {name}", flush=True)
    else:
        failed += 1
        msg = f"  [FAIL] {name}"
        if detail:
            msg += f": {detail}"
        print(msg, flush=True)
        errors.append(name)

print("=" * 60, flush=True)
print("P3 验证: 交互式 CLI + 三模式入口", flush=True)
print("=" * 60, flush=True)

# ===== 1. CLI 模块导入 =====
print("\n--- 1. CLI 模块导入 ---", flush=True)

try:
    from ai_test_framework.agent_core.cli import InteractiveCLI, CommandHandler, ProgressDisplay
    check("CLI 模块导入", True)
except Exception as e:
    check("CLI 模块导入", False, str(e))

try:
    from ai_test_framework.agent_core.cli.repl import InteractiveCLI as REPL
    check("InteractiveCLI 类", True)
except Exception as e:
    check("InteractiveCLI 类", False, str(e))

try:
    from ai_test_framework.agent_core.cli.commands import CommandHandler as CH
    check("CommandHandler 类", True)
except Exception as e:
    check("CommandHandler 类", False, str(e))

try:
    from ai_test_framework.agent_core.cli.progress import ProgressDisplay as PD
    check("ProgressDisplay 类", True)
except Exception as e:
    check("ProgressDisplay 类", False, str(e))

# ===== 2. InteractiveCLI 创建 =====
print("\n--- 2. InteractiveCLI 创建 ---", flush=True)

try:
    from ai_test_framework.agent_core.llm.dummy import DummyLLM
    from ai_test_framework.agent_core.tools import register_all_tools, ToolRegistry
    from ai_test_framework.agent_core.engine import AgentConfig
    
    llm = DummyLLM()
    registry = ToolRegistry()
    stats = register_all_tools(registry)
    config = AgentConfig(max_steps=5, verbose=False)
    
    cli = InteractiveCLI(
        llm=llm,
        registry=registry,
        config=config,
        config_path="test.yaml",
        mock_mode=True,
        project_type="internal",
    )
    check("InteractiveCLI 创建", cli is not None)
    check("CLI.engine 已绑定", cli.engine is not None)
    check("CLI.cmd_handler 已绑定", cli.cmd_handler is not None)
    check("CLI.progress 已绑定", cli.progress is not None)
    check("CLI.mock_mode", cli.mock_mode is True)
    check("CLI.project_type", cli.project_type == "internal")
except Exception as e:
    check("InteractiveCLI 创建", False, str(e))

# ===== 3. CommandHandler 命令处理 =====
print("\n--- 3. CommandHandler 命令处理 ---", flush=True)

try:
    # 使用上面创建的 cli
    handler = cli.cmd_handler
    check("CommandHandler 创建", handler is not None)
    
    # 命令映射表完整性
    expected_cmds = ["help", "status", "plan", "skip", "pause", "resume", 
                     "redo", "config", "memory", "tools", "stages", "quit"]
    for cmd in expected_cmds:
        check(f"命令 /{cmd}", cmd in handler._commands, f"缺失: {cmd}")
    
    # 快捷命令
    check("快捷命令 /h", "h" in handler._commands)
    check("快捷命令 /s", "s" in handler._commands)
    check("快捷命令 /q", "q" in handler._commands)
    
    # current_status 属性
    status = cli.current_status
    check("current_status 返回字典", isinstance(status, dict))
    check("status.running", "running" in status)
    check("status.paused", "paused" in status)
    check("status.current_step", "current_step" in status)
    
except Exception as e:
    check("CommandHandler 测试", False, str(e))

# ===== 4. ProgressDisplay =====
print("\n--- 4. ProgressDisplay ---", flush=True)

try:
    from ai_test_framework.agent_core.planner.planner import Plan, PlanStep
    
    progress = ProgressDisplay()
    check("ProgressDisplay 创建", True)
    
    # 创建测试计划
    plan = Plan(
        task="test task",
        steps=[
            PlanStep(id="s1", description="配置解析", tool="parse_config", stage="S1", priority=0),
            PlanStep(id="s2", description="需求提取", tool="extract_requirements", stage="S1", priority=1),
            PlanStep(id="s3", description="策略生成", tool="generate_strategy", stage="S2", priority=2),
        ],
        strategy="standard",
    )
    
    # 展示计划（只验证不崩溃）
    progress.display_plan(plan)
    check("display_plan 不崩溃", True)
    
    progress.display_step(3, "parse_config", {"path": "test.yaml"}, 30)
    check("display_step 不崩溃", True)
    
    progress.display_observation("parse_config", "成功: 配置已解析", True)
    check("display_observation 不崩溃", True)
    
    progress.display_plan_progress(plan)
    check("display_plan_progress 不崩溃", True)
    
    # 阶段名映射
    check("STAGE_NAMES S1", progress.STAGE_NAMES.get("S1") == "需求分析")
    check("STAGE_NAMES S10", progress.STAGE_NAMES.get("S10") == "报告生成")
    
    # 状态图标
    check("STATUS_ICONS completed", progress.STATUS_ICONS.get("completed") == "✅")
    check("STATUS_ICONS failed", progress.STATUS_ICONS.get("failed") == "❌")
    
except Exception as e:
    check("ProgressDisplay 测试", False, str(e))

# ===== 5. main.py 三模式入口 =====
print("\n--- 5. main.py 三模式入口 ---", flush=True)

try:
    # 验证 argparse 定义包含 interactive
    import argparse
    # 直接检查 main.py 源码中有 interactive
    main_path = "ai_test_framework/main.py"
    with open(main_path, encoding='utf-8') as f:
        main_src = f.read()
    check("main.py 包含 interactive", "interactive" in main_src)
    check("main.py 包含 run_interactive", "run_interactive" in main_src)
    check("main.py 包含 _build_llm", "_build_llm" in main_src)
    check("main.py 包含 _build_registry", "_build_registry" in main_src)
    
    # 验证三种模式都在 choices 中
    check("choices 含 pipeline", '"pipeline"' in main_src)
    check("choices 含 agent", '"agent"' in main_src)
    check("choices 含 interactive", '"interactive"' in main_src)
    
except Exception as e:
    check("main.py 验证", False, str(e))

# ===== 6. 端到端交互式执行（模拟） =====
print("\n--- 6. 端到端交互式执行（模拟） ---", flush=True)

try:
    # 创建完整配置的 CLI
    llm2 = DummyLLM()
    registry2 = ToolRegistry()
    register_all_tools(registry2)
    config2 = AgentConfig(
        max_steps=3,  # 限制3步避免太长
        enable_planner=True,
        enable_memory=True,
        plan_first=True,
        verbose=False,
    )
    
    cli2 = InteractiveCLI(
        llm=llm2,
        registry=registry2,
        config=config2,
        config_path="test.yaml",
        mock_mode=True,
        project_type="internal",
    )
    
    # 模拟端到端执行（不通过 REPL 主循环，直接调用执行方法）
    # 这里不调 start()，因为那会阻塞等待输入
    # 验证 engine 可以跑通
    result = cli2.engine.run(
        task="测试internal项目",
        config_path="test.yaml",
        mock_mode=True,
        project_type="internal",
    )
    
    check("Engine 端到端执行", result is not None)
    check("执行有步骤记录", len(result.steps) > 0, f"steps={len(result.steps)}")
    check("执行有结果摘要", len(result.summary) > 0)
    check("AgentResult.success", isinstance(result.success, bool))
    
    # 验证 progress display 展示结果不崩溃
    cli2.progress.display_result(result)
    check("display_result 不崩溃", True)
    
    # 验证记忆
    if result.memory_summary:
        st = result.memory_summary.get("short_term", {})
        check("记忆短期条数", st.get("total", 0) >= 0)
    
    # 验证命令处理
    handler2 = cli2.cmd_handler
    handler2.handle("help")
    check("/help 不崩溃", True)
    
    handler2.handle("status")
    check("/status 不崩溃", True)
    
    handler2.handle("config")
    check("/config 不崩溃", True)
    
    handler2.handle("memory")
    check("/memory 不崩溃", True)
    
    handler2.handle("tools")
    check("/tools 不崩溃", True)
    
    # 退出命令
    handler2.handle("quit")
    check("/quit 执行", not cli2._running)
    
except Exception as e:
    check("端到端测试", False, str(e))

# ===== 结果汇总 =====
print("\n" + "=" * 60, flush=True)
total = passed + failed
print(f"P3 验证完成: {passed}/{total} 通过", flush=True)
if failed > 0:
    print(f"失败项: {errors}", flush=True)
    sys.exit(1)
else:
    print("全部通过！", flush=True)
    sys.exit(0)
