"""
外部 Agent 决策提供者
======================
让外部 Agent（如 WorkBuddy、自定义脚本、HTTP 客户端）驱动测试流程。

支持两种通信方式：
1. HTTP API — 启动 HTTP 服务，外部通过 REST 接口驱动
2. Stdin/Stdout — 标准输入输出协议，进程间通信

协议设计：
- 每个决策步骤：Engine 发送 DecisionContext → 外部返回 DecisionResult
- 外部可以查看状态、选择工具、修改参数、跳过步骤
"""

from __future__ import annotations

import json
import sys
import time
import threading
import logging
from http.server import HTTPServer, BaseHTTPRequestHandler
from typing import Optional, Callable
from urllib.parse import urlparse, parse_qs

from .base import (
    DecisionProvider,
    DecisionResult,
    DecisionContext,
    DecisionMode,
    ConfirmationRequest,
    ConfirmationResponse,
)

logger = logging.getLogger(__name__)


class _DecisionWaiter:
    """
    决策等待器
    
    Engine 调用 decide() 时，如果外部还没给决策结果，
    就阻塞等待直到外部提交决策。
    """
    
    def __init__(self):
        self._event = threading.Event()
        self._result: Optional[DecisionResult] = None
        self._context: Optional[DecisionContext] = None
    
    def set_context(self, context: DecisionContext):
        self._context = context
        self._event.clear()
    
    def submit_result(self, result: DecisionResult):
        self._result = result
        self._event.set()
    
    def wait(self, timeout: float = 300) -> Optional[DecisionResult]:
        self._event.wait(timeout=timeout)
        return self._result
    
    @property
    def current_context(self) -> Optional[DecisionContext]:
        return self._context


class ExternalAgentProvider(DecisionProvider):
    """
    外部 Agent 决策提供者
    
    适用于：
    - WorkBuddy AI 驱动（我直接做决策）
    - 自定义脚本驱动
    - 其他 HTTP 客户端驱动
    
    使用方式：
    1. 创建 Provider，启动 HTTP 服务
    2. Engine 运行时，每步暂停等待外部决策
    3. 外部通过 HTTP API 查看状态并提交决策
    """
    
    def __init__(
        self,
        host: str = "127.0.0.1",
        port: int = 8765,
        mode: str = "http",          # "http" 或 "stdio"
        auto_sequence: list[dict] | None = None,  # 自动执行序列（无外部连接时降级）
        decision_timeout: float = 300,  # 决策超时（秒）
    ):
        """
        Args:
            host: HTTP 监听地址
            port: HTTP 监听端口
            mode: 通信模式 "http" 或 "stdio"
            auto_sequence: 无外部连接时的降级自动序列
            decision_timeout: 等待决策的超时时间
        """
        super().__init__()
        self.host = host
        self.port = port
        self.comm_mode = mode
        self.auto_sequence = auto_sequence or []
        self.decision_timeout = decision_timeout
        
        # 决策等待器
        self._waiter = _DecisionWaiter()
        
        # HTTP 服务
        self._server: Optional[HTTPServer] = None
        self._server_thread: Optional[threading.Thread] = None
        
        # 自动序列索引
        self._auto_index = 0
        
        # 执行历史
        self._history: list[dict] = []
        
        # 外部连接状态
        self._external_connected = False
    
    @property
    def mode(self) -> DecisionMode:
        return DecisionMode.EXTERNAL
    
    def start_server(self):
        """启动 HTTP 服务（供外部 Agent 连接）"""
        if self.comm_mode != "http":
            return
        
        provider_ref = self  # 闭包引用
        
        class DecisionHandler(BaseHTTPRequestHandler):
            """HTTP 请求处理器"""
            
            def do_GET(self):
                parsed = urlparse(self.path)
                
                if parsed.path == "/status":
                    # 获取当前状态
                    ctx = provider_ref._waiter.current_context
                    if ctx:
                        self._json_response({
                            "status": "waiting_for_decision",
                            "context": ctx.to_dict(),
                            "history_count": len(provider_ref._history),
                        })
                    else:
                        self._json_response({
                            "status": "idle",
                            "message": "Engine 尚未启动或已完成",
                        })
                
                elif parsed.path == "/tools":
                    # 获取可用工具列表
                    ctx = provider_ref._waiter.current_context
                    if ctx:
                        self._json_response({
                            "tools": ctx.available_tools,
                            "tools_text": ctx.available_tools_text,
                        })
                    else:
                        self._json_response({"tools": [], "message": "无上下文"})
                
                elif parsed.path == "/history":
                    # 获取执行历史
                    self._json_response({
                        "history": provider_ref._history[-20:],  # 最近20条
                        "total": len(provider_ref._history),
                    })
                
                elif parsed.path == "/stats":
                    self._json_response(provider_ref.get_stats())
                
                elif parsed.path == "/connect":
                    # Driver 宣告连接（不提交决策，仅标记外部已连接）
                    provider_ref._external_connected = True
                    self._json_response({
                        "status": "connected",
                        "message": "外部 Agent 已连接",
                    })
                
                else:
                    self._json_response({"error": f"未知路径: {parsed.path}"}, 404)
            
            def do_POST(self):
                parsed = urlparse(self.path)
                
                if parsed.path == "/decide":
                    # 外部提交决策
                    content_length = int(self.headers.get('Content-Length', 0))
                    body = self.rfile.read(content_length).decode('utf-8')
                    data = json.loads(body)
                    
                    result = DecisionResult(
                        thought=data.get("thought", ""),
                        tool_calls=data.get("tool_calls", []),
                        is_complete=data.get("is_complete", False),
                        needs_user_input=data.get("needs_user_input", False),
                        user_prompt=data.get("user_prompt", ""),
                        provider_name="external-http",
                    )
                    
                    provider_ref._external_connected = True
                    provider_ref._waiter.submit_result(result)
                    
                    self._json_response({
                        "status": "decision_accepted",
                        "decision_count": provider_ref._decision_count,
                    })
                
                elif parsed.path == "/confirm":
                    # 确认请求响应
                    content_length = int(self.headers.get('Content-Length', 0))
                    body = self.rfile.read(content_length).decode('utf-8')
                    data = json.loads(body)
                    
                    # 存储确认结果
                    provider_ref._last_confirmation = ConfirmationResponse(
                        approved=data.get("approved", True),
                        modified_args=data.get("modified_args", {}),
                        override_tool=data.get("override_tool", ""),
                        comment=data.get("comment", ""),
                    )
                    provider_ref._confirmation_event.set()
                    
                    self._json_response({"status": "confirmation_accepted"})
                
                else:
                    self._json_response({"error": f"未知路径: {parsed.path}"}, 404)
            
            def _json_response(self, data: dict, status: int = 200):
                self.send_response(status)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.end_headers()
                self.wfile.write(json.dumps(data, ensure_ascii=False, indent=2).encode('utf-8'))
            
            def do_OPTIONS(self):
                self.send_response(200)
                self.send_header("Access-Control-Allow-Origin", "*")
                self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
                self.send_header("Access-Control-Allow-Headers", "Content-Type")
                self.end_headers()
            
            def log_message(self, format, *args):
                logger.debug(f"DecisionAPI: {format % args}")
        
        self._server = HTTPServer((self.host, self.port), DecisionHandler)
        self._server_thread = threading.Thread(
            target=self._server.serve_forever,
            daemon=True,
        )
        self._server_thread.start()
        logger.info(f"外部决策 API 启动: http://{self.host}:{self.port}")
        try:
            print(f"[API] 外部决策 API: http://{self.host}:{self.port}")
        except UnicodeEncodeError:
            pass
    
    def stop_server(self):
        """停止 HTTP 服务"""
        if self._server:
            self._server.shutdown()
            self._server = None
    
    def decide(self, context: DecisionContext) -> DecisionResult:
        """
        等待外部决策
        
        流程：
        1. 将 DecisionContext 放入等待器
        2. 等待外部连接并提交决策（含初始等待期）
        3. 超时则降级为自动序列
        """
        start = time.time()
        self._decision_count += 1
        
        # Stdio 模式
        if self.comm_mode == "stdio":
            return self._decide_stdio(context)
        
        # HTTP 模式：通知外部有新决策点
        self._waiter.set_context(context)
        
        # 等待外部决策（含初始连接等待）
        # 如果外部还没连接，先给 connection_grace 秒让 Driver 连接
        connection_grace = 30.0  # 首次连接等待期（秒）
        effective_timeout = self.decision_timeout
        if not self._external_connected:
            effective_timeout = max(connection_grace, self.decision_timeout)
            logger.info(f"等待外部连接（最多 {effective_timeout}s）...")
        
        result = self._waiter.wait(timeout=effective_timeout)
        
        if result:
            duration_ms = int((time.time() - start) * 1000)
            result.duration_ms = duration_ms
            self._history.append({
                "step": self._decision_count,
                "thought": result.thought,
                "tool_calls": result.tool_calls,
                "duration_ms": duration_ms,
            })
            return result
        
        # 超时，降级为自动序列
        if not self._external_connected:
            logger.warning("外部 Agent 未连接，降级为自动序列")
        else:
            logger.warning("外部决策超时，降级为自动序列")
        
        return self._decide_auto(context)
    
    def _decide_stdio(self, context: DecisionContext) -> DecisionResult:
        """Stdio 模式：通过标准输入输出通信"""
        # 输出当前状态到 stdout
        status = {
            "type": "decision_request",
            "step": self._decision_count,
            "context": context.to_dict(),
        }
        print(f"DECISION_REQUEST:{json.dumps(status, ensure_ascii=False)}", flush=True)
        
        # 从 stdin 读取决策
        line = sys.stdin.readline().strip()
        if not line:
            return DecisionResult(thought="无输入，跳过", provider_name="external-stdio")
        
        try:
            data = json.loads(line)
            return DecisionResult(
                thought=data.get("thought", ""),
                tool_calls=data.get("tool_calls", []),
                is_complete=data.get("is_complete", False),
                provider_name="external-stdio",
            )
        except json.JSONDecodeError:
            # 简单文本输入：当作 thought
            return DecisionResult(thought=line, provider_name="external-stdio")
    
    def _decide_auto(self, context: DecisionContext) -> DecisionResult:
        """降级模式：按预设自动序列执行"""
        if self._auto_index < len(self.auto_sequence):
            step = self.auto_sequence[self._auto_index]
            self._auto_index += 1
            
            return DecisionResult(
                thought=f"自动执行 {step['name']}（步骤 {self._auto_index}/{len(self.auto_sequence)}）",
                tool_calls=[step],
                provider_name="external-auto",
            )
        else:
            return DecisionResult(
                thought="全部步骤已完成",
                is_complete=True,
                provider_name="external-auto",
            )
    
    def confirm(self, request: ConfirmationRequest) -> ConfirmationResponse:
        """外部确认"""
        if self.comm_mode == "http" and self._external_connected:
            # 通过 HTTP 等待确认
            self._last_confirmation = None
            self._confirmation_event = threading.Event()
            
            # 通知外部有确认请求（由下次 GET /status 返回）
            self._pending_confirmation = request
            
            self._confirmation_event.wait(timeout=60)
            if self._last_confirmation:
                return self._last_confirmation
        
        return ConfirmationResponse(approved=True)
    
    def on_observation(self, tool_name: str, observation: str, success: bool) -> None:
        self._history.append({
            "tool": tool_name,
            "success": success,
            "observation": observation[:200],
        })
    
    def get_stats(self) -> dict:
        stats = super().get_stats()
        stats.update({
            "external_connected": self._external_connected,
            "history_size": len(self._history),
            "comm_mode": self.comm_mode,
            "auto_index": self._auto_index,
            "auto_total": len(self.auto_sequence),
        })
        if self.comm_mode == "http":
            stats["api_url"] = f"http://{self.host}:{self.port}"
        return stats
