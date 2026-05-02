#!/usr/bin/env python3
"""
P2 验证脚本
===========
验证 Memory 系统 + Planner + Engine 集成的完整性
"""

import sys
import io
import time
import logging

# 关闭 logging 控制台输出
logging.disable(logging.CRITICAL)

# Windows 编码修复
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', line_buffering=True)
sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8', line_buffering=True)

# 项目路径
from pathlib import Path
ROOT = Path(__file__).parent.parent.parent
sys.path.insert(0, str(ROOT))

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
print("P2 验证: Memory + Planner + Engine 集成", flush=True)
print("=" * 60, flush=True)


# ========== 1. Memory 基础 ==========
print("\n[1] Memory 基础模块", flush=True)

from ai_test_framework.agent_core.memory.base import MemoryEntry, MemoryType, BaseMemory

entry = MemoryEntry(
    type=MemoryType.FACT,
    content="测试项目类型为内部项目",
    importance=0.7,
    tags=["project", "internal"],
    source="s1",
)

check("MemoryEntry 创建", entry.id and len(entry.id) == 12)
check("MemoryEntry 类型", entry.type == MemoryType.FACT)
check("MemoryEntry to_dict", isinstance(entry.to_dict(), dict) and entry.to_dict()["type"] == "fact")
check("MemoryEntry to_prompt_text", "[fact]" in entry.to_prompt_text())


# ========== 2. 短期记忆 ==========
print("\n[2] 短期记忆", flush=True)

from ai_test_framework.agent_core.memory.short_term import ShortTermMemory

stm = ShortTermMemory(max_entries=50)
check("ShortTermMemory 创建", stm.count() == 0)

stm.add_conversation("user", "帮我测试项目A")
stm.add_conversation("assistant", "好的，我来规划测试方案")
stm.add_observation("parse_config", "配置解析完成", success=True)
stm.add_error("check_connectivity", "连接超时")

check("ShortTermMemory 添加4条", stm.count() == 4)

results = stm.search(memory_type=MemoryType.CONVERSATION)
check("搜索对话类型", len(results) == 2)

errors_found = stm.get_recent_errors(limit=5)
check("获取最近错误", len(errors_found) == 1 and "连接超时" in errors_found[0].content)

observations = stm.get_recent_observations(limit=5)
check("获取最近观察", len(observations) == 1)

conv_text = stm.get_conversation_text()
check("对话上下文文本", "帮我测试项目A" in conv_text)

summary = stm.get_summary()
check("短期记忆摘要", summary["total"] == 4 and summary["conversation_turns"] == 2)

stm_small = ShortTermMemory(max_entries=3)
for i in range(5):
    stm_small.add(MemoryEntry(content=f"entry_{i}"))
check("FIFO 淘汰", stm_small.count() == 3)


# ========== 3. 长期记忆 ==========
print("\n[3] 长期记忆", flush=True)

from ai_test_framework.agent_core.memory.long_term import LongTermMemory
import tempfile

with tempfile.TemporaryDirectory() as tmpdir:
    ltm = LongTermMemory(storage_path=tmpdir)
    check("LongTermMemory 创建", ltm.count() == 0)

    ltm.add_experience("金融项目需加强安全测试", tags=["financial", "security"], importance=0.9)
    ltm.add_experience("内部项目可简化性能测试", tags=["internal", "performance"], importance=0.7)
    ltm.add_pattern("S4环境检测失败通常因URL配置错误", pattern_type="error_pattern")
    ltm.add_fact("项目A使用Vue3框架", source="s1", tags=["vue3"])

    check("LongTermMemory 添加4条", ltm.count() == 4)

    results = ltm.search(query="金融")
    check("关键词搜索", len(results) >= 1 and "金融" in results[0].content)

    results = ltm.search(tags=["financial"])
    check("标签搜索", len(results) >= 1)

    results = ltm.search_similar_project("financial")
    check("相似项目搜索", len(results) >= 1)

    results = ltm.search_error_pattern("环境检测")
    check("错误模式搜索", len(results) >= 1)

    save_ok = ltm.save()
    check("持久化保存", save_ok)

    ltm2 = LongTermMemory(storage_path=tmpdir)
    check("持久化加载", ltm2.count() == 4)

    prompt_text = ltm.get_relevant_for_prompt(project_type="financial")
    check("Prompt 相关记忆", "金融" in prompt_text)


# ========== 4. 工作记忆 ==========
print("\n[4] 工作记忆", flush=True)

from ai_test_framework.agent_core.memory.working_memory import WorkingMemory

wm = WorkingMemory()
check("WorkingMemory 创建", wm.count() == 0)

wm.set_data("project_config", {"name": "项目A", "type": "internal"}, source="s1")
wm.set_data("api_cases", [{"id": "API-001"}], source="s3")
check("设置工作数据", wm.has_data("project_config") and wm.has_data("api_cases"))

get_result = wm.get_data("project_config")
check("获取工作数据", get_result is not None and get_result["name"] == "项目A")
check("数据不存在", not wm.has_data("nonexistent"))

wm.set_todos([
    {"id": "t1", "description": "解析配置", "tool": "parse_config", "stage": "S1"},
    {"id": "t2", "description": "项目分类", "tool": "classify_project", "stage": "S1"},
    {"id": "t3", "description": "生成策略", "tool": "generate_strategy", "stage": "S2"},
])

check("设置待办列表", len(wm.todos) == 3)

next_todo = wm.get_next_todo()
check("获取下一个待办", next_todo is not None and next_todo.id == "t1")

wm.update_todo("t1", "completed", "配置解析成功")
wm.update_todo("t2", "completed", "分类为internal")
progress = wm.get_todo_progress()
check("待办进度", progress["completed"] == 2 and progress["pending"] == 1)

wm.update_stage("S1", "running")
wm.update_stage("S1", "completed", summary="需求分析完成")
wm.update_stage("S2", "running")

check("阶段状态更新", wm.stages["S1"].status == "completed")
check("已完成阶段", "S1" in wm.get_completed_stages())
check("阶段进度文本", "[OK] S1" in wm.get_stage_progress_text())

wm.save_snapshot("after_s1")
check("快照保存", wm.get_snapshot("after_s1") is not None)

status_text = wm.get_status_for_prompt()
check("Prompt 状态文本", "S1" in status_text and "待办" in status_text)


# ========== 5. 记忆管理器 ==========
print("\n[5] 记忆管理器", flush=True)

from ai_test_framework.agent_core.memory.manager import MemoryManager

with tempfile.TemporaryDirectory() as tmpdir:
    mm = MemoryManager(long_term_path=tmpdir)
    check("MemoryManager 创建", mm.session_id is not None)

    mm.record_observation("parse_config", "配置解析完成", success=True, data={"project": "A"})
    mm.record_observation("check_connectivity", "连接超时", success=False)

    check("工作数据同步", mm.working.has_data("parse_config"))
    check("短期记忆记录", mm.short_term.count() == 2)

    mm.record_decision("跳过性能测试", reason="项目为API类型", source="planner")
    mm.record_plan("测试项目A", steps=[{"description": "解析配置"}, {"description": "执行测试"}])

    context = mm.get_relevant_context(task="测试项目A", project_type="internal")
    check("相关上下文", len(context) > 0)

    mm.short_term.add(MemoryEntry(
        type=MemoryType.EXPERIENCE,
        content="金融项目安全测试经验",
        importance=0.9,
        tags=["financial"],
    ))
    mm.promote_to_long_term()
    ltm_count = mm.long_term.count()
    check("晋升到长期记忆", ltm_count >= 1)

    mm.end_session(save=True)
    check("会话结束保存", not mm.long_term._dirty)


# ========== 6. Planner ==========
print("\n[6] Planner", flush=True)

from ai_test_framework.agent_core.planner.planner import Planner, Plan, PlanStep
from ai_test_framework.agent_core.llm.dummy import DummyLLM

with tempfile.TemporaryDirectory() as tmpdir:
    dummy_llm = DummyLLM()
    mm = MemoryManager(long_term_path=tmpdir)
    planner = Planner(llm=dummy_llm, memory=mm)

    plan = planner.create_plan("测试项目A", project_type="internal")
    check("创建计划", plan is not None and plan.total_steps > 0)
    check("计划策略", plan.strategy in ("sequential", "adaptive", "focused"))
    check("计划步骤有阶段", all(s.stage.startswith("S") for s in plan.steps if s.stage))

    next_step = plan.next_step
    check("获取下一步", next_step is not None and next_step.status == "pending")

    planner.update_step(next_step.id, "completed", "完成")
    check("步骤状态更新", next_step.status == "completed")

    progress_text = plan.get_progress_text()
    check("进度文本", "[OK]" in progress_text)

    failed_step = PlanStep(id="test_fail", description="测试步骤", tool="some_tool", fallback="跳过")
    failed_step.status = "failed"
    new_plan = planner.replan("测试失败", failed_step=failed_step)
    check("重新规划", new_plan is not None)
    check("失败步骤回退", failed_step.status == "skipped")

    check("S4失败需要重新规划", planner.should_replan("check_connectivity", False))
    check("成功不需要重新规划", not planner.should_replan("generate_api_cases", True))


# ========== 7. PlanStep 和 Plan 数据结构 ==========
print("\n[7] Plan 数据结构", flush=True)

step1 = PlanStep(id="s1", description="步骤1", tool="parse_config", stage="S1", priority=0)
step2 = PlanStep(id="s2", description="步骤2", tool="classify_project", stage="S1", dependencies=["s1"], priority=1)
step3 = PlanStep(id="s3", description="步骤3", tool="generate_strategy", stage="S2", dependencies=["s2"], priority=2)

plan = Plan(task="测试", steps=[step1, step2, step3])
check("Plan 创建", plan.total_steps == 3)
check("Plan pending", len(plan.pending_steps) == 3)
check("Plan next_step", plan.next_step.id == "s1")

step1.status = "completed"
check("Plan next_step 更新", plan.next_step.id == "s2")

check("PlanStep to_dict", isinstance(step1.to_dict(), dict))
check("Plan to_prompt_text", "测试" in plan.to_prompt_text())


# ========== 8. DummyLLM ==========
print("\n[8] DummyLLM", flush=True)

from ai_test_framework.agent_core.llm.dummy import DummyLLM

dummy = DummyLLM()
resp1 = dummy.chat(messages=[{"role": "user", "content": "test"}])
check("DummyLLM 有 tool_call", resp1.has_tool_calls)
check("DummyLLM 第一个工具", resp1.tool_calls[0].name == "parse_config")
check("DummyLLM 连接测试", dummy.test_connection())

dummy2 = DummyLLM(sequence=[{"name": "parse_config", "arguments": {}}])
r1 = dummy2.chat(messages=[])
check("DummyLLM 序列步骤1", r1.tool_calls[0].name == "parse_config")
r2 = dummy2.chat(messages=[])
check("DummyLLM 序列结束", r2.finish_reason.value == "stop" and not r2.has_tool_calls)


# ========== 9. Engine 集成 ==========
print("\n[9] Engine 集成", flush=True)

from ai_test_framework.agent_core.engine import AgentEngine, AgentConfig
from ai_test_framework.agent_core.tools import register_all_tools, ToolRegistry

registry = ToolRegistry()
stats = register_all_tools(registry)
check("工具注册", stats.get("total", 0) > 0)

dummy_llm = DummyLLM()
agent_config = AgentConfig(
    max_steps=5,
    enable_planner=True,
    enable_memory=True,
    plan_first=True,
    verbose=False,
)

engine = AgentEngine(llm=dummy_llm, registry=registry, config=agent_config)
check("Engine 创建", engine is not None)
check("Engine 有 Memory", engine.memory is not None)
check("Engine 有 Planner", engine.planner is not None)

result = engine.run(task="测试项目A", mock_mode=True, project_type="internal")
check("Engine 执行返回结果", result is not None)
check("Engine 结果有计划", result.plan is not None)
check("Engine 结果有记忆摘要", result.memory_summary is not None)
check("Engine 执行了步骤", len(result.steps) > 0)


# ========== 10. AgentConfig ==========
print("\n[10] AgentConfig", flush=True)

from ai_test_framework.agent_core.engine import AgentConfig

config = AgentConfig()
check("默认最大步骤", config.max_steps == 30)
check("默认启用规划器", config.enable_planner)
check("默认启用记忆", config.enable_memory)
check("默认先规划", config.plan_first)


# ========== 汇总 ==========
print("\n" + "=" * 60, flush=True)
total = passed + failed
print(f"P2 验证完成: {passed}/{total} 通过", flush=True)
if failed > 0:
    print(f"失败项: {errors}", flush=True)
    sys.exit(1)
else:
    print("全部通过！", flush=True)
    sys.exit(0)
