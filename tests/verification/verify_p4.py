"""
P4 验证脚本
==========
验证 Tool依赖注入 / Mock数据工厂 / 事件系统 / 断点续跑

运行方式:
  python -m ai_test_framework.agent_core.verify_p4
"""

import sys
import os
import json
import tempfile
import shutil
from pathlib import Path

# 确保可导入
ROOT = Path(__file__).parent.parent.parent
sys.path.insert(0, str(ROOT))


class P4Verifier:
    """P4 验证器"""
    
    def __init__(self):
        self.passed = 0
        self.failed = 0
        self.results = []
    
    def check(self, name: str, condition: bool, detail: str = ""):
        if condition:
            self.passed += 1
            self.results.append(("✅", name, detail))
        else:
            self.failed += 1
            self.results.append(("❌", name, detail))
    
    def summary(self):
        total = self.passed + self.failed
        print(f"\n{'='*60}")
        print(f"P4 验证结果: {self.passed}/{total} 通过")
        print(f"{'='*60}")
        for icon, name, detail in self.results:
            print(f"  {icon} {name}" + (f" — {detail}" if detail else ""))
        if self.failed > 0:
            print(f"\n⚠️ {self.failed} 项未通过")
        return self.failed == 0


def verify_dependency_injection(v: P4Verifier):
    """验证 Tool 依赖注入"""
    print("\n--- 1. Tool 依赖注入 ---")
    
    from ai_test_framework.agent_core.tools.dependency import (
        ToolDependencyManager, DependencySpec,
    )
    from ai_test_framework.agent_core.context import WorkingData
    
    mgr = ToolDependencyManager()
    wd = WorkingData()
    
    # 1.1 默认依赖注册
    deps_s9 = mgr.get_dependencies("s9_evaluate_quality")
    v.check("S9工具依赖已注册", len(deps_s9) > 0, f"{len(deps_s9)}个依赖")
    
    # 1.2 依赖注入 - 空参数 + 有数据
    wd.aggregated_result = {"domains": {}, "overall_pass_rate": 0.9}
    wd.weight_config = {"weights": {"functional": 0.55}}
    
    merged, errors = mgr.inject("s9_evaluate_quality", {}, wd)
    v.check("依赖注入-自动填充", "aggregated_result" in merged, 
            f"参数: {list(merged.keys())}")
    v.check("依赖注入-无缺失错误", len(errors) == 0, f"错误: {errors}")
    
    # 1.3 依赖注入 - LLM已提供参数不覆盖
    merged2, _ = mgr.inject("s9_evaluate_quality", {"aggregated_result": "custom"}, wd)
    v.check("依赖注入-不覆盖已有参数", merged2["aggregated_result"] == "custom")
    
    # 1.4 依赖就绪检查
    wd2 = WorkingData()  # 空 WorkingData
    ready, missing = mgr.check_readiness("s9_evaluate_quality", wd2)
    v.check("依赖检查-缺失时不可用", not ready, f"缺失: {missing}")
    
    wd2.aggregated_result = {"test": True}
    ready2, missing2 = mgr.check_readiness("s9_evaluate_quality", wd2)
    v.check("依赖检查-满足时可用", ready2, f"缺失: {missing2}")
    
    # 1.5 自定义依赖注册
    mgr.register("custom_tool", [
        DependencySpec("project_config", "config", required=True, description="测试依赖"),
    ])
    deps = mgr.get_dependencies("custom_tool")
    v.check("自定义依赖注册", len(deps) == 1 and deps[0].param_name == "config")
    
    # 1.6 S5 工具依赖（ui_cases 必需）
    ready_s5, missing_s5 = mgr.check_readiness("s5_execute_ui_tests", wd2)
    v.check("S5依赖-无ui_cases不可用", not ready_s5)
    
    wd2.ui_cases = [{"case_id": "UI-001"}]
    ready_s5b, _ = mgr.check_readiness("s5_execute_ui_tests", wd2)
    v.check("S5依赖-有ui_cases可用", ready_s5b)
    
    # 1.7 S10 依赖链
    wd3 = WorkingData()
    ready_s10, missing_s10 = mgr.check_readiness("s10_generate_docx", wd3)
    v.check("S10依赖-空数据不可用", not ready_s10, f"缺失: {missing_s10}")


def verify_mock_data(v: P4Verifier):
    """验证 Mock 数据工厂"""
    print("\n--- 2. Mock 数据工厂 ---")
    
    from ai_test_framework.agent_core.tools.mock_data import MockDataFactory, ExceptionSimulator
    
    factory = MockDataFactory()
    
    # 2.1 各阶段 mock 数据可用
    test_tools = [
        "s1_parse_config", "s1_extract_requirements", "s1_classify_project",
        "s1_configure_weights", "s1_analyze_changes",
        "s2_generate_strategy", "s2_trim_scope", "s2_estimate_resources",
        "s3_parse_openapi", "s3_generate_api_cases", "s3_generate_ui_cases",
        "s3_generate_perf_cases", "s3_generate_security_cases",
        "s4_check_connectivity", "s4_prebuild_auth", "s4_check_health",
        "s5_execute_ui_tests",
        "s6_execute_api_tests",
        "s7_run_performance", "s7_analyze_stability", "s7_analyze_bottleneck",
        "s8_run_security_scan", "s8_detect_business_vulns",
        "s8_filter_false_positives", "s8_build_attack_chains",
        "s9_aggregate_results", "s9_evaluate_quality",
        "s9_assess_risk", "s9_decide_release",
        "s10_assemble_report", "s10_generate_docx",
        "s10_generate_html", "s10_generate_dashboard",
    ]
    
    success_count = 0
    for tool_name in test_tools:
        data = MockDataFactory.get_mock_data(tool_name)
        if data is not None and isinstance(data, dict):
            success_count += 1
    
    v.check("Mock数据覆盖全部阶段", success_count == len(test_tools),
            f"{success_count}/{len(test_tools)}")
    
    # 2.2 Mock 数据结构合理性
    config_data = MockDataFactory.get_mock_data("s1_parse_config")
    v.check("S1 mock-包含project_name", "project_name" in config_data)
    v.check("S1 mock-包含base_url", "base_url" in config_data)
    
    api_data = MockDataFactory.get_mock_data("s6_execute_api_tests")
    v.check("S6 mock-包含total_cases", "total_cases" in api_data)
    v.check("S6 mock-包含pass_rate", "pass_rate" in api_data)
    
    perf_data = MockDataFactory.get_mock_data("s7_analyze_stability")
    v.check("S7 mock-包含cv_results", "cv_results" in perf_data)
    
    security_data = MockDataFactory.get_mock_data("s8_build_attack_chains")
    v.check("S8 mock-包含chains", "chains" in security_data)
    
    # 2.3 基于参数的动态 mock
    classify_int = MockDataFactory.get_mock_data("s1_classify_project", project_type="internal")
    classify_fin = MockDataFactory.get_mock_data("s1_classify_project", project_type="financial")
    v.check("动态Mock-不同项目类型不同结果", 
            classify_int["project_type"] != classify_fin["project_type"])
    
    # 2.4 has_mock 检查
    v.check("has_mock-存在工具", MockDataFactory.has_mock("s1_parse_config"))
    v.check("has_mock-不存在工具", not MockDataFactory.has_mock("nonexistent_tool"))
    
    # 2.5 异常模拟器
    sim = ExceptionSimulator(enabled=True, failure_rate=1.0)
    v.check("异常模拟-100%失败率", sim.should_simulate_failure("s5_execute_ui_tests"))
    
    error_msg = sim.get_simulated_error("s5_execute_ui_tests")
    v.check("异常模拟-有错误消息", error_msg is not None and len(error_msg) > 0)
    
    sim_off = ExceptionSimulator(enabled=False)
    v.check("异常模拟-关闭时不触发", not sim_off.should_simulate_failure("any_tool"))
    
    sim_rare = ExceptionSimulator(enabled=True, failure_rate=0.0)
    v.check("异常模拟-0%不触发", not sim_rare.should_simulate_failure("any_tool"))


def verify_events(v: P4Verifier):
    """验证事件系统"""
    print("\n--- 3. 事件系统 ---")
    
    from ai_test_framework.agent_core.events import (
        EventBus, AgentEvent, EventType, CLIEventListener,
    )
    
    bus = EventBus()
    
    # 3.1 订阅与发布
    received = []
    def listener(event: AgentEvent):
        received.append(event)
    
    bus.subscribe(EventType.ENGINE_START, listener)
    bus.emit_simple(EventType.ENGINE_START, message="test")
    v.check("事件订阅-收到事件", len(received) == 1)
    v.check("事件订阅-事件类型正确", received[0].type == EventType.ENGINE_START)
    
    # 3.2 全局监听器
    global_received = []
    def global_listener(event: AgentEvent):
        global_received.append(event)
    
    bus.subscribe_all(global_listener)
    bus.emit_simple(EventType.STEP_ACTION, tool_name="test")
    bus.emit_simple(EventType.STAGE_COMPLETE, stage="S1")
    v.check("全局监听-收到所有事件", len(global_received) == 2)
    
    # 3.3 事件历史
    history = bus.get_history()
    v.check("事件历史-记录完整", len(history) >= 3)
    
    history_start = bus.get_history(EventType.ENGINE_START)
    v.check("事件历史-按类型过滤", len(history_start) >= 1)
    
    # 3.4 取消订阅
    bus.unsubscribe(EventType.ENGINE_START, listener)
    received_before = len(received)
    bus.emit_simple(EventType.ENGINE_START, message="test2")
    v.check("取消订阅-不再收到", len(received) == received_before)
    
    # 3.5 AgentEvent 序列化
    event = AgentEvent(type=EventType.STEP_COMPLETE, data={"step": 1})
    d = event.to_dict()
    v.check("事件序列化-包含type", "type" in d)
    v.check("事件序列化-包含data", "data" in d)
    v.check("事件序列化-包含timestamp", "timestamp" in d)
    
    # 3.6 CLI 监听器（不崩溃即可）
    cli_listener = CLIEventListener(verbose=False)
    cli_listener(AgentEvent(type=EventType.ENGINE_START, data={"message": "test"}))
    v.check("CLI监听器-不崩溃", True)
    
    # 3.7 事件类型覆盖
    all_types = list(EventType)
    v.check("事件类型-足够丰富", len(all_types) >= 15, f"{len(all_types)}种")


def verify_checkpoint(v: P4Verifier):
    """验证断点续跑"""
    print("\n--- 4. 断点续跑 ---")
    
    from ai_test_framework.agent_core.checkpoint import CheckpointManager
    from ai_test_framework.agent_core.context import WorkingData
    
    # 用临时目录
    tmp_dir = tempfile.mkdtemp(prefix="checkpoint_test_")
    try:
        mgr = CheckpointManager(output_dir=tmp_dir)
        wd = WorkingData()
        
        # 4.1 保存快照
        wd.project_config = {"project_name": "测试项目"}
        wd.requirements = [{"req_id": "R001"}]
        wd.api_cases = [{"case_id": "API-001"}]
        
        path = mgr.save(
            task="全链路测试",
            working_data=wd,
            steps=[{"step": 1, "action": "parse_config", "observation": "OK"}],
            completed_stages={"S1", "S2", "S3"},
            current_stage="S4",
            total_tokens=500,
            duration_seconds=10.5,
            mock_mode=True,
            config_path="./config.yaml",
        )
        v.check("快照保存-返回路径", path != "", f"路径: {path}")
        
        # 4.2 加载快照
        snapshot = mgr.load(path)
        v.check("快照加载-非空", snapshot is not None)
        v.check("快照加载-包含meta", "meta" in snapshot)
        v.check("快照加载-包含working_data", "working_data" in snapshot)
        v.check("快照加载-包含steps", "steps" in snapshot)
        
        meta = snapshot.get("meta", {})
        v.check("快照-meta.completed_stages", 
                set(meta.get("completed_stages", [])) == {"S1", "S2", "S3"})
        v.check("快照-meta.current_stage", meta.get("current_stage") == "S4")
        v.check("快照-meta.mock_mode", meta.get("mock_mode") == True)
        
        # 4.3 恢复 WorkingData
        wd2 = WorkingData()
        mgr.restore_working_data(snapshot, wd2)
        v.check("恢复WorkingData-project_config", 
                wd2.project_config is not None and wd2.project_config.get("project_name") == "测试项目")
        v.check("恢复WorkingData-requirements", 
                wd2.requirements is not None and len(wd2.requirements) > 0)
        
        # 4.4 推断恢复阶段
        resume = mgr.get_resume_stage(snapshot)
        v.check("推断恢复阶段-S4", resume == "S4", f"恢复到: {resume}")
        
        # 4.5 latest 快照
        latest = mgr.get_latest()
        v.check("latest快照-可加载", latest is not None)
        v.check("latest快照-内容一致", latest["meta"]["checkpoint_id"] == meta["checkpoint_id"])
        
        # 4.6 列出快照
        checkpoints = mgr.list_checkpoints()
        v.check("列出快照-非空", len(checkpoints) >= 1)
        
        # 4.7 has_checkpoint
        v.check("has_checkpoint-有快照", mgr.has_checkpoint())
        
        # 4.8 多次保存 + 清理
        for i in range(12):
            mgr.save(
                task=f"测试{i}",
                working_data=wd,
                steps=[],
                completed_stages={f"S{i+1}"} if i < 10 else set(),
                current_stage=f"S{i+2}" if i < 9 else "S10",
            )
        
        deleted = mgr.cleanup(keep_count=5)
        v.check("快照清理-删除旧快照", deleted > 0, f"删除{deleted}个")
        
        remaining = mgr.list_checkpoints()
        v.check("快照清理-保留数量", len(remaining) <= 6, f"剩余{len(remaining)}个")
        
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def verify_engine_integration(v: P4Verifier):
    """验证 Engine 集成（依赖注入 + Mock + 事件 + 快照）"""
    print("\n--- 5. Engine 集成测试 ---")
    
    from ai_test_framework.agent_core.engine import AgentEngine, AgentConfig
    from ai_test_framework.agent_core.llm.dummy import DummyLLM
    from ai_test_framework.agent_core.tools import register_all_tools, ToolRegistry
    from ai_test_framework.agent_core.events import EventBus, EventType
    from ai_test_framework.agent_core.context import WorkingData
    
    # 5.1 创建引擎
    tmp_dir = tempfile.mkdtemp(prefix="engine_test_")
    try:
        event_bus = EventBus()
        events_received = []
        event_bus.subscribe_all(lambda e: events_received.append(e))
        
        registry = ToolRegistry()
        register_all_tools(registry)
        
        llm = DummyLLM()
        config = AgentConfig(
            max_steps=30,
            enable_planner=True,
            enable_memory=True,
            plan_first=True,
            verbose=False,
            enable_events=True,
            event_bus=event_bus,
            enable_checkpoint=True,
            checkpoint_dir=tmp_dir,
        )
        
        engine = AgentEngine(llm=llm, registry=registry, config=config)
        
        v.check("Engine创建-依赖管理器", engine.dep_manager is not None)
        v.check("Engine创建-事件总线", engine.event_bus is not None)
        v.check("Engine创建-快照管理器", engine.checkpoint is not None)
        v.check("Engine创建-异常模拟器", engine._exception_sim is not None)
        
        # 5.2 运行完整链路（mock模式）
        result = engine.run(
            task="全链路自动化测试",
            config_path="",
            mock_mode=True,
            project_type="internal",
        )
        
        v.check("Engine运行-完成", result is not None)
        v.check("Engine运行-成功", result.success, f"错误: {result.error[:100] if result.error else '无'}")
        v.check("Engine运行-有步骤", len(result.steps) > 0, f"{len(result.steps)}步")
        v.check("Engine运行-有计划", result.plan is not None)
        v.check("Engine运行-有记忆摘要", result.memory_summary is not None)
        
        # 5.3 事件验证
        event_types = [e.type for e in events_received]
        v.check("事件-引擎启动", EventType.ENGINE_START in event_types)
        v.check("事件-引擎结束", EventType.ENGINE_END in event_types)
        v.check("事件-计划创建", EventType.PLAN_CREATED in event_types)
        v.check("事件-工具调用", EventType.STEP_ACTION in event_types)
        
        stage_complete_events = [e for e in events_received if e.type == EventType.STAGE_COMPLETE]
        v.check("事件-阶段完成", len(stage_complete_events) > 0,
                f"{len(stage_complete_events)}个阶段完成事件")
        
        # 5.4 快照验证
        checkpoint_mgr = engine.checkpoint
        latest = checkpoint_mgr.get_latest()
        v.check("快照-自动保存", latest is not None)
        
        if latest:
            completed = latest.get("meta", {}).get("completed_stages", [])
            v.check("快照-记录完成阶段", len(completed) > 0,
                    f"完成: {completed}")
        
        # 5.5 WorkingData 验证（mock 数据注入）
        wd = result.working_data
        v.check("WorkingData-有project_config", 
                wd.project_config is not None and (isinstance(wd.project_config, dict) and len(wd.project_config) > 0),
                f"type={type(wd.project_config).__name__}, val={str(wd.project_config)[:80]}")
        v.check("WorkingData-有api_cases", wd.api_cases is not None and len(wd.api_cases) > 0)
        v.check("WorkingData-有api_results", wd.api_results is not None)
        
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def verify_dependency_injection_with_mock(v: P4Verifier):
    """验证依赖注入与 Mock 的协同"""
    print("\n--- 6. 依赖注入 + Mock 协同 ---")
    
    from ai_test_framework.agent_core.tools.dependency import ToolDependencyManager
    from ai_test_framework.agent_core.tools.mock_data import MockDataFactory
    from ai_test_framework.agent_core.context import WorkingData
    
    mgr = ToolDependencyManager()
    
    # 模拟 S1 完成后的 WorkingData（通过 mock 数据构建）
    wd = WorkingData()
    wd.project_config = MockDataFactory.get_mock_data("s1_parse_config")
    wd.requirements = MockDataFactory.get_mock_data("s1_extract_requirements").get("requirements", [])
    wd.classification = MockDataFactory.get_mock_data("s1_classify_project", project_type="internal")
    wd.weight_config = MockDataFactory.get_mock_data("s1_configure_weights", project_type="internal")
    
    # 6.1 S2 工具可以注入 S1 产出
    merged, errors = mgr.inject("s2_generate_strategy", {}, wd)
    v.check("S2注入-从S1获取数据", 
            "project_type" in merged or "weight_config" in merged,
            f"注入参数: {list(merged.keys())}")
    
    # 6.2 S5 工具需要 ui_cases（S3 产出）
    ready_s5, missing_s5 = mgr.check_readiness("s5_execute_ui_tests", wd)
    v.check("S5-无ui_cases不可用", not ready_s5, f"缺失: {missing_s5}")
    
    # 模拟 S3 完成
    wd.api_cases = MockDataFactory.get_mock_data("s3_generate_api_cases").get("cases_preview", [])
    wd.ui_cases = MockDataFactory.get_mock_data("s3_generate_ui_cases").get("cases_preview", [])
    wd.perf_scenarios = MockDataFactory.get_mock_data("s3_generate_perf_cases").get("scenarios", [])
    
    ready_s5b, _ = mgr.check_readiness("s5_execute_ui_tests", wd)
    v.check("S5-有ui_cases可用", ready_s5b)
    
    # 6.3 S9 需要聚合结果
    ready_s9, missing_s9 = mgr.check_readiness("s9_evaluate_quality", wd)
    v.check("S9-无聚合结果不可用", not ready_s9, f"缺失: {missing_s9}")
    
    # 模拟执行产出
    wd.ui_results = MockDataFactory.get_mock_data("s5_execute_ui_tests")
    wd.api_results = MockDataFactory.get_mock_data("s6_execute_api_tests")
    wd.aggregated_result = MockDataFactory.get_mock_data("s9_aggregate_results")
    
    ready_s9b, _ = mgr.check_readiness("s9_evaluate_quality", wd)
    v.check("S9-有聚合结果可用", ready_s9b)
    
    # 6.4 S10 需要报告数据
    ready_s10, _ = mgr.check_readiness("s10_generate_docx", wd)
    v.check("S10-无report_data不可用", not ready_s10)
    
    wd.report_data = MockDataFactory.get_mock_data("s10_assemble_report")
    ready_s10b, _ = mgr.check_readiness("s10_generate_docx", wd)
    v.check("S10-有report_data可用", ready_s10b)


def main():
    print("=" * 60)
    print("AI Agent v2.0 P4 验证")
    print("Tool依赖注入 / Mock数据 / 事件系统 / 断点续跑")
    print("=" * 60)
    
    v = P4Verifier()
    
    verify_dependency_injection(v)
    verify_mock_data(v)
    verify_events(v)
    verify_checkpoint(v)
    verify_dependency_injection_with_mock(v)
    verify_engine_integration(v)
    
    success = v.summary()
    return 0 if success else 1


if __name__ == "__main__":
    sys.exit(main())
