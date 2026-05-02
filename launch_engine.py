#!/usr/bin/env python3
"""
轻量级联调启动器
================
分两步跑：
  1. 终端1: python launch_engine.py          # 启动 Engine（External HTTP 模式）
  2. 终端2: python launch_driver.py          # 启动 Driver 客户端
  
或者一体化:
  python launch_engine.py --auto              # Engine + Driver 一起跑
"""

import sys
import time
import threading
from pathlib import Path

ROOT_DIR = Path(__file__).parent
sys.path.insert(0, str(ROOT_DIR.parent))


def start_engine(config_path: str, port: int = 8765):
    """启动 Engine（External HTTP 模式 + Mock）"""
    from ai_test_framework.agent_core.engine import AgentEngine, AgentConfig
    from ai_test_framework.agent_core.decision.external import ExternalAgentProvider
    from ai_test_framework.agent_core.tools import register_all_tools, ToolRegistry
    from ai_test_framework.agent_core.llm.dummy import DummyLLM
    
    print("=" * 60)
    print("AI 测试引擎 - External HTTP 模式")
    print("=" * 60)
    
    # 1. 构建 LLM（mock 模式用 DummyLLM）
    llm = DummyLLM()
    print(f"LLM: DummyLLM (mock)")
    
    # 2. 构建工具注册表
    registry = ToolRegistry()
    register_all_tools(registry)
    print(f"工具: {len(registry)} 个")
    
    # 3. 构建 ExternalAgentProvider（HTTP 模式）
    auto_sequence = DummyLLM.DEFAULT_SEQUENCE  # 降级序列
    provider = ExternalAgentProvider(
        host="127.0.0.1",
        port=port,
        mode="http",
        auto_sequence=auto_sequence,
    )
    
    # 启动 HTTP 服务
    provider.start_server()
    print(f"决策 API: http://127.0.0.1:{port}")
    print()
    
    # 4. 构建引擎
    agent_config = AgentConfig(
        max_steps=40,
        enable_planner=True,
        enable_memory=True,
        plan_first=True,
        verbose=True,
        decision_mode="external",
        external_host="127.0.0.1",
        external_port=port,
        external_comm="http",
    )
    
    engine = AgentEngine(
        llm=llm,
        registry=registry,
        config=agent_config,
        decision_provider=provider,
    )
    
    # 5. 运行
    print("等待外部驱动连接...")
    print("（Driver 连接后将自动开始执行）")
    print()
    
    result = engine.run(
        task="全链路自动化测试 - External 驱动模式",
        config_path=config_path,
        mock_mode=True,
        project_type="internal",
    )
    
    # 6. 输出结果
    print()
    print("=" * 60)
    print("执行结果")
    print("=" * 60)
    print(f"成功: {result.success}")
    print(f"摘要: {result.summary}")
    print(f"步骤: {len(result.steps)}")
    print(f"Token: {result.total_tokens}")
    print(f"耗时: {result.duration_seconds:.1f}s")
    
    if result.error:
        print(f"错误: {result.error}")
    
    # Provider 统计
    stats = provider.get_stats()
    print(f"\n决策统计:")
    print(f"  模式: {stats['mode']}")
    print(f"  决策数: {stats['decisions_made']}")
    print(f"  外部连接: {stats['external_connected']}")
    
    # 停止服务
    provider.stop_server()
    
    return 0 if result.success else 1


def start_driver(port: int = 8765, step_by_step: bool = False):
    """启动 Driver 客户端"""
    from driver_bridge import DriverBridge
    
    driver = DriverBridge(
        base_url=f"http://127.0.0.1:{port}",
        step_by_step=step_by_step,
        delay=0.5,
    )
    return driver.run()


def run_auto(config_path: str, port: int = 8765):
    """一体化模式：Engine 在子线程跑，Driver 在主线程跑"""
    
    # Engine 在子线程
    engine_result = [None]
    
    def _engine_thread():
        try:
            ret = start_engine(config_path, port)
            engine_result[0] = ret
        except Exception as e:
            print(f"Engine 异常: {e}")
            engine_result[0] = 1
    
    t = threading.Thread(target=_engine_thread, daemon=True)
    t.start()
    
    # 等待 Engine HTTP 服务就绪
    print("等待 Engine 启动...")
    import httpx
    for _ in range(60):
        try:
            resp = httpx.get(f"http://127.0.0.1:{port}/status", timeout=2.0)
            if resp.status_code == 200:
                break
        except Exception:
            pass
        time.sleep(1.0)
    else:
        print("❌ Engine 启动超时")
        return 1
    
    print("✅ Engine 已就绪，启动 Driver...")
    print()
    
    # Driver 在主线程
    success = start_driver(port=port)
    
    # 等待 Engine 线程结束
    t.join(timeout=30)
    
    return 0 if success else 1


if __name__ == "__main__":
    import argparse
    
    parser = argparse.ArgumentParser(description="联调启动器")
    parser.add_argument("--config", "-c", default=str(ROOT_DIR / "test_config.yaml"), help="Config YAML path")
    parser.add_argument("--mode", choices=["engine", "driver", "auto"], default="auto", help="启动模式")
    parser.add_argument("--port", type=int, default=8765, help="HTTP port")
    parser.add_argument("--step-by-step", action="store_true", help="Driver 步进模式")
    
    args = parser.parse_args()
    
    if args.mode == "engine":
        sys.exit(start_engine(args.config, args.port))
    elif args.mode == "driver":
        success = start_driver(args.port, args.step_by_step)
        sys.exit(0 if success else 1)
    else:
        sys.exit(run_auto(args.config, args.port))
