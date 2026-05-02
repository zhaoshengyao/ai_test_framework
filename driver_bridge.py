#!/usr/bin/env python3
"""
外部驱动桥接脚本
================
模拟"WorkBuddy AI 驱动"的客户端，通过 HTTP API 连接 ExternalAgentProvider，
按 S1→S10 正确顺序自动做决策。

零 Token 消耗！用于全链路联调验证。

用法:
  python driver_bridge.py --config config.yaml
  python driver_bridge.py --config config.yaml --port 8765
  python driver_bridge.py --config config.yaml --step-by-step  # 每步暂停等确认

协议:
  1. Engine 启动 ExternalAgentProvider HTTP 服务 (端口 8765)
  2. 本脚本作为 HTTP 客户端连接
  3. 循环: GET /status → 看上下文 → POST /decide → 提交决策
  4. 直到任务完成
"""

import sys
import json
import time
import argparse
from pathlib import Path

import httpx

# 将项目根目录加入 path
ROOT_DIR = Path(__file__).parent
sys.path.insert(0, str(ROOT_DIR.parent))


# ===== 决策策略 =====
# 模拟"AI驱动"的智能决策：根据当前阶段和已完成步骤，决定下一步调什么工具

STAGE_SEQUENCE = [
    # S1: 需求分析
    {"name": "s1_parse_config", "arguments": {"config_path": ""}, "stage": "S1"},
    {"name": "s1_classify_project", "arguments": {}, "stage": "S1"},
    {"name": "s1_configure_weights", "arguments": {"project_type": "internal"}, "stage": "S1"},
    # S2: 策略生成
    {"name": "s2_generate_strategy", "arguments": {}, "stage": "S2"},
    {"name": "s2_trim_scope", "arguments": {}, "stage": "S2"},
    # S3: 用例生成
    {"name": "s3_generate_api_cases", "arguments": {}, "stage": "S3"},
    {"name": "s3_generate_ui_cases", "arguments": {}, "stage": "S3"},
    {"name": "s3_generate_perf_cases", "arguments": {}, "stage": "S3"},
    # S4: 环境准备
    {"name": "s4_check_connectivity", "arguments": {}, "stage": "S4"},
    {"name": "s4_prebuild_auth", "arguments": {}, "stage": "S4"},
    # S5: UI测试执行
    {"name": "s5_execute_ui_tests", "arguments": {}, "stage": "S5"},
    # S6: 接口测试执行
    {"name": "s6_execute_api_tests", "arguments": {}, "stage": "S6"},
    # S7: 性能测试
    {"name": "s7_run_performance", "arguments": {}, "stage": "S7"},
    {"name": "s7_analyze_stability", "arguments": {}, "stage": "S7"},
    {"name": "s7_analyze_bottleneck", "arguments": {}, "stage": "S7"},
    # S8: 安全测试
    {"name": "s8_run_security_scan", "arguments": {}, "stage": "S8"},
    {"name": "s8_detect_business_vulns", "arguments": {}, "stage": "S8"},
    {"name": "s8_filter_false_positives", "arguments": {}, "stage": "S8"},
    {"name": "s8_build_attack_chains", "arguments": {}, "stage": "S8"},
    # S9: 评估决策
    {"name": "s9_aggregate_results", "arguments": {}, "stage": "S9"},
    {"name": "s9_evaluate_quality", "arguments": {}, "stage": "S9"},
    {"name": "s9_assess_risk", "arguments": {}, "stage": "S9"},
    {"name": "s9_decide_release", "arguments": {}, "stage": "S9"},
    # S10: 报告生成
    {"name": "s10_assemble_report", "arguments": {}, "stage": "S10"},
    {"name": "s10_generate_docx", "arguments": {}, "stage": "S10"},
    {"name": "s10_generate_html", "arguments": {}, "stage": "S10"},
    {"name": "s10_generate_dashboard", "arguments": {}, "stage": "S10"},
    {"name": "s10_save_knowledge", "arguments": {}, "stage": "S10"},
]


class DriverBridge:
    """外部驱动桥接客户端"""
    
    def __init__(
        self,
        base_url: str = "http://127.0.0.1:8765",
        step_by_step: bool = False,
        delay: float = 0.5,
    ):
        self.base_url = base_url
        self.step_by_step = step_by_step
        self.delay = delay
        self.client = httpx.Client(timeout=30.0)
        self.step_index = 0
        self.total_steps = len(STAGE_SEQUENCE)
        self.decisions_made = 0
        self.errors = []
    
    def connect(self) -> bool:
        """宣告连接（让 Engine 知道外部已就绪）"""
        try:
            resp = self.client.get(f"{self.base_url}/connect")
            resp.raise_for_status()
            return resp.json().get("status") == "connected"
        except Exception as e:
            return False
    
    def get_status(self) -> dict:
        """获取当前 Engine 状态"""
        try:
            resp = self.client.get(f"{self.base_url}/status")
            resp.raise_for_status()
            return resp.json()
        except httpx.ConnectError:
            return {"status": "not_connected"}
        except Exception as e:
            return {"status": "error", "message": str(e)}
    
    def get_tools(self) -> dict:
        """获取可用工具列表"""
        try:
            resp = self.client.get(f"{self.base_url}/tools")
            resp.raise_for_status()
            return resp.json()
        except Exception as e:
            return {"tools": [], "error": str(e)}
    
    def submit_decision(self, thought: str, tool_calls: list[dict], is_complete: bool = False) -> dict:
        """提交决策"""
        payload = {
            "thought": thought,
            "tool_calls": tool_calls,
            "is_complete": is_complete,
        }
        try:
            resp = self.client.post(f"{self.base_url}/decide", json=payload)
            resp.raise_for_status()
            return resp.json()
        except Exception as e:
            return {"error": str(e)}
    
    def make_decision(self, context: dict | None = None) -> tuple[str, list[dict], bool]:
        """
        根据当前状态做决策
        
        Returns:
            (thought, tool_calls, is_complete)
        """
        if self.step_index < self.total_steps:
            step = STAGE_SEQUENCE[self.step_index]
            self.step_index += 1
            
            stage = step["stage"]
            thought = (
                f"[{stage}] 执行 {step['name']} "
                f"（步骤 {self.step_index}/{self.total_steps}）"
            )
            tool_calls = [{"name": step["name"], "arguments": step["arguments"]}]
            
            return thought, tool_calls, False
        else:
            return "全部测试阶段已完成，生成报告。", [], True
    
    def wait_for_engine(self, max_wait: float = 60.0) -> bool:
        """等待 Engine HTTP 服务就绪"""
        start = time.time()
        while time.time() - start < max_wait:
            status = self.get_status()
            if status.get("status") in ("waiting_for_decision", "idle"):
                return True
            time.sleep(0.5)
        return False
    
    def run(self):
        """主循环：驱动 Engine 完成 S1→S10"""
        print("=" * 60)
        print("外部驱动桥接 - WorkBuddy AI Driver")
        print("=" * 60)
        print(f"目标: {self.base_url}")
        print(f"步进模式: {self.step_by_step}")
        print(f"步骤总数: {self.total_steps}")
        print()
        
        # 1. 等待 Engine 就绪
        print("等待 Engine 启动...")
        if not self.wait_for_engine(max_wait=120):
            print("[ERR] Engine 启动超时！")
            return False
        print("[OK] Engine 已就绪")
        
        # 1.5 宣告连接
        if self.connect():
            print("[OK] 已连接 Engine（外部驱动模式）")
        else:
            print("[WARN] 连接宣告失败，继续尝试...")
        print()
        
        # 2. 主决策循环
        max_rounds = self.total_steps + 5  # 额外5轮容错
        
        for round_num in range(1, max_rounds + 1):
            # 获取当前状态
            status = self.get_status()
            engine_status = status.get("status", "unknown")
            
            if engine_status == "idle":
                # Engine 可能还没到决策点
                time.sleep(0.3)
                status = self.get_status()
                engine_status = status.get("status", "unknown")
                if engine_status == "idle":
                    # 可能已经完成
                    print("Engine 已空闲，可能任务已完成")
                    break
            
            if engine_status not in ("waiting_for_decision", "idle"):
                print(f"Engine 状态异常: {engine_status}")
                time.sleep(1.0)
                continue
            
            # 做决策
            context = status.get("context")
            thought, tool_calls, is_complete = self.make_decision(context)
            
            # 步进模式：每步暂停等用户确认
            if self.step_by_step and not is_complete:
                tc_name = tool_calls[0]["name"] if tool_calls else "N/A"
                print(f"\n  下一步: {tc_name}")
                print(f"  思考: {thought}")
                input("  按 Enter 继续，输入 skip 跳过...")
            
            # 提交决策
            result = self.submit_decision(thought, tool_calls, is_complete)
            
            if "error" in result:
                print(f"  [ERR] 决策提交失败: {result['error']}")
                self.errors.append(result["error"])
                time.sleep(1.0)
                continue
            
            self.decisions_made += 1
            
            # 显示进度
            tc_name = tool_calls[0]["name"] if tool_calls else "完成"
            stage = STAGE_SEQUENCE[self.step_index - 1]["stage"] if self.step_index > 0 and self.step_index <= self.total_steps else "END"
            print(f"  [{stage}] [OK] {tc_name}  ({self.step_index}/{self.total_steps})")
            
            if is_complete:
                print("\n[DONE] 全部决策已完成！")
                break
            
            # 等待 Engine 处理
            time.sleep(self.delay)
        
        # 发送完成信号（确保 Engine 知道任务结束）
        if not is_complete and self.step_index >= self.total_steps:
            time.sleep(0.3)
            self.submit_decision(
                thought="全部测试阶段已完成，报告已生成。",
                tool_calls=[],
                is_complete=True,
            )
            print("\n[DONE] 完成信号已发送！")
        
        # 3. 打印统计
        print()
        print("=" * 60)
        print("驱动统计")
        print("=" * 60)
        print(f"决策次数: {self.decisions_made}")
        print(f"当前步骤: {self.step_index}/{self.total_steps}")
        if self.errors:
            print(f"错误数: {len(self.errors)}")
            for e in self.errors:
                print(f"  - {e}")
        
        # 获取最终历史
        try:
            resp = self.client.get(f"{self.base_url}/history")
            history = resp.json()
            print(f"执行历史: {history.get('total', 0)} 条")
        except Exception:
            pass
        
        return len(self.errors) == 0


def run_engine_and_driver(config_path: str, port: int = 8765, step_by_step: bool = False):
    """
    一体化启动：先启动 Engine（External HTTP 模式），再启动 Driver
    
    使用子进程方式避免阻塞
    """
    import subprocess
    
    # 1. 启动 Engine 进程
    engine_cmd = [
        sys.executable, "-m", "ai_test_framework.main",
        "--config", config_path,
        "--mode", "agent",
        "--mock",
        "--driver", "external",
        "--external-port", str(port),
        "--external-comm", "http",
    ]
    
    print("启动 Engine 进程...")
    print(f"  命令: {' '.join(engine_cmd)}")
    print()
    
    engine_proc = subprocess.Popen(
        engine_cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        bufsize=1,
        encoding="utf-8",
    )
    
    # 2. 等待一下让 Engine 启动
    time.sleep(3.0)
    
    # 3. 启动 Driver
    driver = DriverBridge(
        base_url=f"http://127.0.0.1:{port}",
        step_by_step=step_by_step,
    )
    
    try:
        success = driver.run()
    except KeyboardInterrupt:
        print("\n用户中断")
        success = False
    finally:
        # 4. 清理
        print("\n关闭 Engine 进程...")
        engine_proc.terminate()
        try:
            engine_proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            engine_proc.kill()
        
        # 打印 Engine 输出
        if engine_proc.stdout:
            output = engine_proc.stdout.read()
            if output.strip():
                print()
                print("=" * 60)
                print("Engine 输出")
                print("=" * 60)
                print(output[-3000:])  # 最后3000字符
    
    return 0 if success else 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="外部驱动桥接 - WorkBuddy AI Driver")
    parser.add_argument("--config", "-c", required=True, help="Config YAML path")
    parser.add_argument("--port", type=int, default=8765, help="Engine HTTP port (default: 8765)")
    parser.add_argument("--step-by-step", action="store_true", help="Step-by-step mode (pause each step)")
    parser.add_argument("--url", default="", help="Connect to existing Engine (skip auto-start)")
    parser.add_argument("--delay", type=float, default=0.5, help="Delay between decisions (seconds)")
    
    args = parser.parse_args()
    
    if args.url:
        # 只启动 Driver，连接已有 Engine
        driver = DriverBridge(
            base_url=args.url,
            step_by_step=args.step_by_step,
            delay=args.delay,
        )
        success = driver.run()
        sys.exit(0 if success else 1)
    else:
        # 一体化启动：Engine + Driver
        sys.exit(run_engine_and_driver(
            config_path=args.config,
            port=args.port,
            step_by_step=args.step_by_step,
        ))
