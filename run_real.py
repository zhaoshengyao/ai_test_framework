#!/usr/bin/env python3
"""
StableWatch 真实全链路测试
- 模型: glm-4.5-air（1200万token额度）
- 目标: 192.168.2.159:8000（StableWatch 后端）
- mock_mode: False（真实请求）
- 引擎优化: v2.0.15（S9/S10 dict→dataclass + _log 递归修复 + result_aggregator None防御）
"""
import sys, os, traceback, time

BASE = r'c:\Users\Yoga X1\WorkBuddy\20260325134215\ai_test_framework'
LOG = os.path.join(BASE, 'real_run.log')

try:
    sys.path.insert(0, os.path.dirname(BASE))
    sys.path.insert(0, BASE)
    os.chdir(BASE)
    os.environ['PYTHONIOENCODING'] = 'utf-8'
    
    # 日志（行缓冲模式，确保实时写入磁盘）
    log = open(LOG, 'w', encoding='utf-8', buffering=1)
    sys.stdout = log
    sys.stderr = log
    
    start_time = time.time()
    print(f"=== StableWatch 真实全链路测试 ===", flush=True)
    print(f"开始时间: {time.strftime('%Y-%m-%d %H:%M:%S')}", flush=True)
    
    # 构建引擎
    from ai_test_framework.agent_core.llm.base import LLMConfig
    from ai_test_framework.agent_core.llm.openai_client import OpenAILLM
    from ai_test_framework.agent_core.tools import register_all_tools, ToolRegistry
    from ai_test_framework.agent_core.engine import AgentEngine, AgentConfig
    from ai_test_framework.agent_core.decision import EmbeddedLLMProvider
    from ai_test_framework.agent_core.prompts.templates import PromptManager
    print("导入完成", flush=True)
    
    _api_key = os.environ.get("GLM_API_KEY", "")
    if not _api_key:
        raise EnvironmentError("请设置环境变量 GLM_API_KEY（智谱 API Key）")
    llm_config = LLMConfig.glm(
        api_key=_api_key,
        model="glm-4.5-air",
    )
    llm = OpenAILLM(llm_config)
    print(f"LLM: {llm_config.model}", flush=True)
    
    registry = ToolRegistry()
    register_all_tools(registry)
    print(f"工具注册: {len(registry)} 个", flush=True)
    
    prompt_mgr = PromptManager()
    provider = EmbeddedLLMProvider(llm=llm, prompt_manager=prompt_mgr)
    agent_config = AgentConfig(
        max_steps=40,
        max_tokens_budget=800000,
        enable_planner=True,
        enable_memory=True,
        plan_first=True,
        verbose=True,
        enable_checkpoint=False,  # 禁用断点续跑，避免旧 checkpoint 干扰
    )
    engine = AgentEngine(llm=llm, registry=registry, config=agent_config, decision_provider=provider)
    print("Engine 构建完成", flush=True)
    
    # 任务配置
    config_path = os.path.join(BASE, "projects", "stablewatch_config.yaml")
    task = f"Full-chain automated testing for StableWatch, config: {config_path}"
    
    print(f"\n{'='*60}", flush=True)
    print(f"开始真实模式执行 (mock_mode=False)...", flush=True)
    print(f"{'='*60}\n", flush=True)
    
    result = engine.run(
        task=task,
        config_path=config_path,
        mock_mode=False,           # 真实模式！
        project_type="internal",
    )
    
    elapsed = time.time() - start_time
    
    print(f"\n{'='*60}", flush=True)
    print(f"SUCCESS: {result.success}", flush=True)
    print(f"STEPS: {len(result.steps)}", flush=True)
    print(f"TOKENS: {result.total_tokens}", flush=True)
    print(f"DURATION: {elapsed:.1f}s", flush=True)
    if result.error:
        print(f"ERROR: {result.error}", flush=True)
    print(f"\n{'='*60}", flush=True)
    print("SUMMARY:", flush=True)
    print(result.summary, flush=True)

except Exception as e:
    try:
        log = open(LOG, 'a', encoding='utf-8')
        log.write(f"\nFATAL: {e}\n")
        traceback.print_exc(file=log)
        log.close()
    except Exception:
        pass
    raise
finally:
    try:
        log.close()
    except Exception:
        pass
