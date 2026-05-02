#!/usr/bin/env python3
import sys, os, traceback

BASE = r'c:\Users\Yoga X1\WorkBuddy\20260325134215\ai_test_framework'
LOG = os.path.join(BASE, 'glm45_run.log')

try:
    sys.path.insert(0, os.path.dirname(BASE))
    sys.path.insert(0, BASE)  # skills/ 等模块在 ai_test_framework/ 下
    os.chdir(BASE)  # 确保 cwd 是 ai_test_framework/
    os.environ['PYTHONIOENCODING'] = 'utf-8'
    
    # 重定向到日志文件
    log = open(LOG, 'w', encoding='utf-8')
    sys.stdout = log
    sys.stderr = log

    print("=== glm-4.5-air 全流程测试 ===", flush=True)
    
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
    print("LLM 构建完成", flush=True)

    registry = ToolRegistry()
    register_all_tools(registry)
    print(f"工具注册完成: {len(registry)}", flush=True)

    prompt_mgr = PromptManager()
    provider = EmbeddedLLMProvider(llm=llm, prompt_manager=prompt_mgr)
    agent_config = AgentConfig(max_steps=35, enable_planner=True, enable_memory=True, plan_first=True, verbose=True)
    engine = AgentEngine(llm=llm, registry=registry, config=agent_config, decision_provider=provider)
    print("Engine 构建完成", flush=True)

    config_path = os.path.join(BASE, "projects", "stablewatch_config.yaml")
    task = f"Full-chain automated testing, config: {config_path}"

    print("开始执行...", flush=True)
    result = engine.run(task=task, config_path=config_path, mock_mode=True, project_type="internal")

    print(f"\n{'='*60}", flush=True)
    print(f"SUCCESS: {result.success}", flush=True)
    print(f"STEPS: {len(result.steps)}", flush=True)
    print(f"TOKENS: {result.total_tokens}", flush=True)
    print(f"DURATION: {result.duration_seconds}s", flush=True)
    if result.error:
        print(f"ERROR: {result.error}", flush=True)
    print(result.summary, flush=True)

except Exception as e:
    # 确保异常也写到日志
    try:
        log = open(LOG, 'a', encoding='utf-8')
        log.write(f"FATAL: {e}\n")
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
