#!/usr/bin/env python3
"""
AI 全链路软件测试自动化系统 - 入口
====================================
用法:
  # v1.0 Pipeline 模式（原有）
  python main.py --config config.yaml --mode pipeline
  python main.py --config config.yaml --mode pipeline --mock

  # v2.0 Agent 模式（LLM 驱动，批处理）
  python main.py --config config.yaml --mode agent --llm deepseek --api-key YOUR_KEY
  python main.py --config config.yaml --mode agent --mock  # 模拟模式

  # v2.0 交互模式（REPL 对话式）
  python main.py --config config.yaml --mode interactive --mock
  python main.py --config config.yaml --mode interactive --llm deepseek --api-key YOUR_KEY

  # P6: 三种驱动模式
  python main.py --config config.yaml --mode agent --driver embedded --llm deepseek --api-key YOUR_KEY
  python main.py --config config.yaml --mode agent --driver external --external-port 8765
  python main.py --config config.yaml --mode agent --driver hybrid --llm deepseek --api-key YOUR_KEY --external-port 8765
"""

import sys
import argparse
from pathlib import Path

# Windows 终端/重定向默认 GBK，强制设置为 UTF-8 避免 emoji 等字符引发 UnicodeEncodeError
if hasattr(sys.stdout, 'reconfigure'):
    try:
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
        sys.stderr.reconfigure(encoding='utf-8', errors='replace')
    except Exception:
        pass

# 将项目根目录加入 path
ROOT_DIR = Path(__file__).parent
sys.path.insert(0, str(ROOT_DIR.parent))


def run_pipeline(config_path: str, mock: bool):
    """v1.0 Pipeline 模式"""
    from ai_test_framework.agent import MasterAgent
    
    agent = MasterAgent(config_path=config_path, mock_mode=mock)
    result = agent.run()
    
    print("\n" + "=" * 60)
    print("Pipeline Mode Result")
    print("=" * 60)
    print(f"Status: {result['message']}")
    print(f"Duration: {result['total_duration']:.1f}s")
    print()
    for stage_name, stage_info in result.get("stages", {}).items():
        status_icon = "OK" if stage_info["status"] == "completed" else "FAIL"
        print(f"  [{status_icon}] {stage_name}: {stage_info['status']} ({stage_info['duration']:.1f}s)")
        if stage_info.get("error"):
            print(f"       Error: {stage_info['error']}")
        if stage_info.get("summary"):
            for k, v in stage_info["summary"].items():
                print(f"       {k}: {v}")
    
    if agent.pipeline.report_files:
        print("\nReport files:")
        for fmt, path in agent.pipeline.report_files.items():
            print(f"  [{fmt.upper()}] {path}")
    
    return 0 if all(s["status"] == "completed" for s in result.get("stages", {}).values()) else 1


def _build_llm(mock: bool, llm_provider: str, api_key: str, base_url: str, model: str):
    """构建 LLM 实例"""
    if mock:
        from ai_test_framework.agent_core.llm.dummy import DummyLLM
        return DummyLLM()
    
    from ai_test_framework.agent_core.llm.base import LLMConfig
    from ai_test_framework.agent_core.llm.openai_client import OpenAILLM
    
    if llm_provider == "deepseek":
        llm_config = LLMConfig.deepseek(api_key=api_key, model=model or "deepseek-chat")
    elif llm_provider == "glm":
        llm_config = LLMConfig.glm(api_key=api_key, model=model or "glm-4-flash")
    elif llm_provider == "qwen":
        llm_config = LLMConfig.qwen(api_key=api_key, model=model or "qwen-plus")
    elif llm_provider == "ollama":
        # P5: 使用独立的 OllamaLLM
        from ai_test_framework.agent_core.llm.ollama import OllamaLLM
        return OllamaLLM(
            base_url=base_url or "http://localhost:11434",
            model=model or "qwen2.5:7b",
        )
    elif llm_provider == "openai":
        llm_config = LLMConfig(
            provider="openai",
            model=model or "gpt-4o",
            api_key=api_key,
            base_url=base_url or "https://api.openai.com/v1",
        )
    else:
        llm_config = LLMConfig(
            provider=llm_provider,
            model=model or "gpt-4o",
            api_key=api_key,
            base_url=base_url,
        )
    
    return OpenAILLM(llm_config)


def _build_registry():
    """构建工具注册表"""
    from ai_test_framework.agent_core.tools import register_all_tools, ToolRegistry
    registry = ToolRegistry()
    register_all_tools(registry)
    return registry


def _build_decision_provider(
    driver: str,
    llm,
    mock: bool,
    external_host: str,
    external_port: int,
    external_comm: str,
    hybrid_auto_approve: bool,
):
    """
    构建 DecisionProvider（P6 新增）
    
    Args:
        driver: 驱动模式 embedded/external/hybrid
        llm: BaseLLM 实例
        mock: 是否模拟模式
        external_host: 外部 Agent HTTP 地址
        external_port: 外部 Agent HTTP 端口
        external_comm: 通信方式 http/stdio
        hybrid_auto_approve: 混合模式默认自动批准
    
    Returns:
        DecisionProvider 实例，或 None（使用原有 LLM 直接驱动）
    """
    from ai_test_framework.agent_core.decision import (
        EmbeddedLLMProvider,
        ExternalAgentProvider,
        HybridProvider,
    )
    from ai_test_framework.agent_core.prompts.templates import PromptManager
    from ai_test_framework.agent_core.llm.dummy import DummyLLM
    
    prompt_mgr = PromptManager()
    
    if driver == "embedded":
        # 内嵌 LLM 模式：包装原有 LLM 决策逻辑
        provider = EmbeddedLLMProvider(
            llm=llm,
            prompt_manager=prompt_mgr,
        )
        return provider
    
    elif driver == "external":
        # 外部 Agent 模式
        # 构建 DummyLLM 的自动序列作为降级
        dummy = DummyLLM() if isinstance(llm, DummyLLM) else DummyLLM()
        auto_seq = dummy.sequence
        
        provider = ExternalAgentProvider(
            host=external_host,
            port=external_port,
            mode=external_comm,
            auto_sequence=auto_seq,
        )
        
        # HTTP 模式需要启动服务
        if external_comm == "http":
            provider.start_server()
        
        return provider
    
    elif driver == "hybrid":
        # 混合模式：内嵌 LLM + 关键决策点外部确认
        embedded = EmbeddedLLMProvider(
            llm=llm,
            prompt_manager=prompt_mgr,
        )
        
        # 外部确认通道
        dummy = DummyLLM() if isinstance(llm, DummyLLM) else DummyLLM()
        external = ExternalAgentProvider(
            host=external_host,
            port=external_port,
            mode=external_comm,
            auto_sequence=dummy.sequence,
        )
        
        if external_comm == "http":
            external.start_server()
        
        provider = HybridProvider(
            llm_provider=embedded,
            external_provider=external,
            default_auto_approve=hybrid_auto_approve,
        )
        return provider
    
    else:
        return None


def run_agent(
    config_path: str, mock: bool, llm_provider: str, api_key: str, 
    base_url: str, model: str, project_type: str,
    driver: str = "embedded",
    external_host: str = "127.0.0.1",
    external_port: int = 8765,
    external_comm: str = "http",
    hybrid_auto_approve: bool = False,
):
    """v2.0 Agent 批处理模式"""
    from ai_test_framework.agent_core.engine import AgentEngine, AgentConfig
    
    llm = _build_llm(mock, llm_provider, api_key, base_url, model)
    registry = _build_registry()
    
    agent_config = AgentConfig(
        max_steps=40,
        enable_planner=True,
        enable_memory=True,
        plan_first=True,
        verbose=True,
        decision_mode=driver,
        external_host=external_host,
        external_port=external_port,
        external_comm=external_comm,
    )
    
    # P6: 构建 DecisionProvider
    decision_provider = _build_decision_provider(
        driver=driver,
        llm=llm,
        mock=mock,
        external_host=external_host,
        external_port=external_port,
        external_comm=external_comm,
        hybrid_auto_approve=hybrid_auto_approve,
    )
    
    if decision_provider:
        # 使用 DecisionProvider 驱动
        engine = AgentEngine(
            llm=llm, registry=registry, config=agent_config,
            decision_provider=decision_provider,
        )
    else:
        # 降级：原有 LLM 直接驱动
        engine = AgentEngine(llm=llm, registry=registry, config=agent_config)
    
    task = f"Full-chain automated testing, config: {config_path}"
    if project_type:
        task += f", project type: {project_type}"
    
    print(f"Driver: {driver}")
    print(f"DecisionProvider: {type(decision_provider).__name__ if decision_provider else 'None (LLM direct)'}")
    print()
    
    result = engine.run(
        task=task,
        config_path=config_path,
        mock_mode=mock,
        project_type=project_type,
    )
    
    print("\n" + "=" * 60)
    print("Agent v2.0 Result")
    print("=" * 60)
    print(result.summary)
    
    if result.plan:
        print(f"\nPlan: {result.plan['strategy']}, {len(result.plan['steps'])} steps")
    
    if result.memory_summary:
        st = result.memory_summary.get("short_term", {})
        lt = result.memory_summary.get("long_term", {})
        print(f"Memory: short-term {st.get('total', 0)}, long-term {lt.get('total', 0)}")
    
    # DecisionProvider 统计
    if decision_provider:
        stats = decision_provider.get_stats()
        print(f"\nDecision Stats: mode={stats['mode']}, decisions={stats['decisions_made']}")
    
    if result.error:
        print(f"Error: {result.error}")
    
    return 0 if result.success else 1


def run_interactive(config_path: str, mock: bool, llm_provider: str, api_key: str,
                    base_url: str, model: str, project_type: str):
    """v2.0 交互模式（REPL）"""
    from ai_test_framework.agent_core.cli import InteractiveCLI
    from ai_test_framework.agent_core.engine import AgentConfig
    
    llm = _build_llm(mock, llm_provider, api_key, base_url, model)
    registry = _build_registry()
    
    agent_config = AgentConfig(
        max_steps=40,
        enable_planner=True,
        enable_memory=True,
        plan_first=True,
        verbose=True,
    )
    
    cli = InteractiveCLI(
        llm=llm,
        registry=registry,
        config=agent_config,
        config_path=config_path,
        mock_mode=mock,
        project_type=project_type,
    )
    
    cli.start()
    return 0


def main():
    parser = argparse.ArgumentParser(description="AI Full-Chain Test Automation System")
    
    # 通用参数
    parser.add_argument("--config", "-c", required=True, help="Config YAML path")
    parser.add_argument("--mock", "-m", action="store_true", help="Mock mode")
    parser.add_argument("--mode", choices=["pipeline", "agent", "interactive"], default="pipeline",
                        help="Mode: pipeline(v1.0) / agent(v2.0) / interactive(v2.0)")
    
    # Agent 模式参数
    parser.add_argument("--llm", default="", help="LLM: openai/deepseek/glm/qwen/ollama")
    parser.add_argument("--api-key", default="", help="LLM API Key")
    parser.add_argument("--base-url", default="", help="LLM API URL")
    parser.add_argument("--model", default="", help="LLM model name")
    parser.add_argument("--project-type", default="", help="Project type: internal/external/saas/financial")
    
    # P6: 驱动模式参数
    parser.add_argument("--driver", choices=["embedded", "external", "hybrid"], default="embedded",
                        help="Decision driver: embedded(LLM) / external(Agent) / hybrid(LLM+confirm)")
    parser.add_argument("--external-host", default="127.0.0.1", help="External agent API host")
    parser.add_argument("--external-port", type=int, default=8765, help="External agent API port")
    parser.add_argument("--external-comm", choices=["http", "stdio"], default="http",
                        help="External communication: http / stdio")
    parser.add_argument("--hybrid-auto-approve", action="store_true",
                        help="Hybrid mode: auto-approve non-critical decisions")
    
    args = parser.parse_args()
    
    config_path = Path(args.config)
    if not config_path.exists():
        print(f"Error: config not found: {config_path}")
        sys.exit(1)
    
    # Agent/Interactive 模式：从 YAML 配置文件读取 LLM 参数作为默认值
    # 命令行参数优先级高于 YAML 配置
    yaml_llm_config = {}
    if args.mode in ("agent", "interactive"):
        try:
            import yaml, re, os
            with open(config_path, 'r', encoding='utf-8') as f:
                _cfg = yaml.safe_load(f) or {}
            def _resolve_env(obj):
                if isinstance(obj, str):
                    m = re.match(r'^\$\{(\w+)\}$', obj.strip())
                    if m:
                        return os.environ.get(m.group(1), '')
                elif isinstance(obj, dict):
                    return {k: _resolve_env(v) for k, v in obj.items()}
                elif isinstance(obj, list):
                    return [_resolve_env(v) for v in obj]
                return obj
            _cfg = _resolve_env(_cfg)
            _agent = _cfg.get("agent", {})
            _llm = _agent.get("llm", {})
            yaml_llm_config = {
                "llm_provider": _llm.get("provider", ""),
                "api_key": _llm.get("api_key", ""),
                "base_url": _llm.get("base_url", ""),
                "model": _llm.get("model", ""),
            }
        except Exception:
            pass  # YAML 解析失败时静默忽略，用命令行参数
    
    # 合并：命令行 > YAML 默认值
    _llm_provider = args.llm or yaml_llm_config.get("llm_provider", "")
    _api_key = args.api_key or yaml_llm_config.get("api_key", "")
    _base_url = args.base_url or yaml_llm_config.get("base_url", "")
    _model = args.model or yaml_llm_config.get("model", "")
    
    print(f"Config: {config_path}")
    print(f"Mode: {args.mode}")
    if args.mode in ("agent", "interactive"):
        print(f"LLM: {_llm_provider or 'mock'}")
        print(f"Mock: {args.mock}")
        if args.mode == "agent":
            print(f"Driver: {args.driver}")
    print()
    
    if args.mode == "pipeline":
        return run_pipeline(str(config_path), args.mock)
    elif args.mode == "agent":
        return run_agent(
            config_path=str(config_path),
            mock=args.mock,
            llm_provider=_llm_provider,
            api_key=_api_key,
            base_url=_base_url,
            model=_model,
            project_type=args.project_type,
            driver=args.driver,
            external_host=args.external_host,
            external_port=args.external_port,
            external_comm=args.external_comm,
            hybrid_auto_approve=args.hybrid_auto_approve,
        )
    else:
        return run_interactive(
            config_path=str(config_path),
            mock=args.mock,
            llm_provider=_llm_provider,
            api_key=_api_key,
            base_url=_base_url,
            model=_model,
            project_type=args.project_type,
        )


if __name__ == "__main__":
    sys.exit(main())
