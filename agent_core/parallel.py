"""
并行执行器
===========
S5-S8 执行阶段的并行调度

核心设计：
1. 阶段依赖图 —— 明确 S1-S4 → S5/S6/S7/S8 → S9 → S10 的依赖关系
2. 并行组 —— S5/S6/S7/S8 同属 execution 并行组，可同时执行
3. Future 模式 —— 每个阶段提交为独立任务，结果通过 Future 收集
4. 容错聚合 —— 部分阶段失败不影响其他阶段，最终聚合时处理

架构：
    S1 → S2 → S3 → S4
                      ↓
              ┌───────┼───────┐
              S5      S6      S7      S8   (并行)
              └───────┼───────┘
                      ↓
                      S9 → S10

注意：
- S5(UI)、S6(API)、S7(性能)、S8(安全) 理论上可并行
- 实际并行受限于：共享资源(auth_pool)、系统资源(CPU/内存)、目标服务承受力
- 提供 max_workers 参数控制并行度
"""

import logging
import time
from concurrent.futures import (
    ThreadPoolExecutor,
    Future,
    as_completed,
)
from dataclasses import dataclass, field
from typing import Any, Callable, Optional

logger = logging.getLogger(__name__)


@dataclass
class ParallelResult:
    """并行执行结果"""
    stage: str
    success: bool
    data: Any = None
    error: str = ""
    duration_seconds: float = 0
    
    def to_dict(self) -> dict:
        return {
            "stage": self.stage,
            "success": self.success,
            "error": self.error,
            "duration_seconds": round(self.duration_seconds, 2),
        }


@dataclass
class ParallelConfig:
    """并行执行配置"""
    max_workers: int = 4           # 最大并行数
    stage_timeout: float = 600     # 单阶段超时（秒）
    fail_fast: bool = False        # 一个失败是否立即终止其他
    retry_failed: bool = False     # 失败阶段是否重试
    retry_count: int = 1           # 重试次数


# 阶段执行函数类型
StageExecutor = Callable[[str, dict], ParallelResult]


class ParallelExecutor:
    """
    并行执行器
    
    管理 S5-S8 执行阶段的并行调度
    
    用法:
        executor = ParallelExecutor(config=ParallelConfig(max_workers=3))
        
        # 注册阶段执行器
        executor.register("S5", ui_test_executor)
        executor.register("S6", api_test_executor)
        executor.register("S7", perf_test_executor)
        executor.register("S8", security_test_executor)
        
        # 执行并行组
        results = executor.execute_group("execution", shared_context)
    """
    
    # 并行组定义
    PARALLEL_GROUPS = {
        "execution": ["S5", "S6", "S7", "S8"],  # 执行阶段可并行
    }
    
    def __init__(self, config: ParallelConfig | None = None):
        self.config = config or ParallelConfig()
        self._executors: dict[str, StageExecutor] = {}
        self._results: dict[str, ParallelResult] = {}
        self._futures: dict[str, Future] = {}
    
    def register(self, stage: str, executor: StageExecutor) -> None:
        """注册阶段执行器"""
        self._executors[stage.upper()] = executor
    
    def execute_group(
        self,
        group_name: str,
        shared_context: dict,
        stages: list[str] | None = None,
    ) -> dict[str, ParallelResult]:
        """
        执行一个并行组
        
        Args:
            group_name: 并行组名（如 "execution"）
            shared_context: 共享上下文（如 auth_pool, api_cases 等）
            stages: 指定要执行的阶段（为空则执行组内全部）
        
        Returns:
            {stage_name: ParallelResult}
        """
        target_stages = stages or self.PARALLEL_GROUPS.get(group_name, [])
        target_stages = [s.upper() for s in target_stages]
        
        # 过滤掉没有注册执行器的阶段
        executable_stages = [s for s in target_stages if s in self._executors]
        
        if not executable_stages:
            logger.warning(f"并行组 '{group_name}' 没有可执行的阶段")
            return {}
        
        logger.info(f"并行执行组 '{group_name}': {executable_stages}, workers={self.config.max_workers}")
        
        results: dict[str, ParallelResult] = {}
        
        with ThreadPoolExecutor(max_workers=self.config.max_workers) as pool:
            # 提交所有阶段
            futures: dict[str, Future] = {}
            for stage in executable_stages:
                future = pool.submit(
                    self._execute_stage_with_timeout,
                    stage, shared_context,
                )
                futures[stage] = future
            
            # 等待结果
            for stage, future in futures.items():
                try:
                    result = future.result(timeout=self.config.stage_timeout)
                    results[stage] = result
                    
                    # fail_fast: 一个失败立即取消其他
                    if self.config.fail_fast and not result.success:
                        logger.warning(f"阶段 {stage} 失败，取消其他阶段")
                        for other_stage, other_future in futures.items():
                            if other_stage != stage and not other_future.done():
                                other_future.cancel()
                        break
                    
                except Exception as e:
                    results[stage] = ParallelResult(
                        stage=stage,
                        success=False,
                        error=f"执行异常: {type(e).__name__}: {e}",
                    )
                    logger.error(f"阶段 {stage} 执行异常: {e}")
        
        # 重试失败阶段
        if self.config.retry_failed:
            results = self._retry_failed(results, shared_context)
        
        # 保存结果
        self._results.update(results)
        
        # 日志
        success_count = sum(1 for r in results.values() if r.success)
        total_count = len(results)
        logger.info(f"并行执行完成: {success_count}/{total_count} 成功")
        
        return results
    
    def execute_stages_sequential(
        self,
        stages: list[str],
        shared_context: dict,
    ) -> dict[str, ParallelResult]:
        """
        顺序执行阶段（非并行，用于调试或资源受限场景）
        """
        results: dict[str, ParallelResult] = {}
        
        for stage in stages:
            stage = stage.upper()
            if stage not in self._executors:
                logger.warning(f"阶段 {stage} 没有注册执行器，跳过")
                continue
            
            logger.info(f"顺序执行阶段: {stage}")
            result = self._execute_stage(stage, shared_context)
            results[stage] = result
            
            if not result.success and self.config.fail_fast:
                logger.warning(f"阶段 {stage} 失败，终止后续执行")
                break
        
        self._results.update(results)
        return results
    
    def _execute_stage(self, stage: str, shared_context: dict) -> ParallelResult:
        """执行单个阶段"""
        executor = self._executors.get(stage)
        if not executor:
            return ParallelResult(
                stage=stage,
                success=False,
                error=f"未注册执行器: {stage}",
            )
        
        start_time = time.time()
        try:
            result = executor(stage, shared_context)
            result.duration_seconds = time.time() - start_time
            return result
        except Exception as e:
            return ParallelResult(
                stage=stage,
                success=False,
                error=f"{type(e).__name__}: {e}",
                duration_seconds=time.time() - start_time,
            )
    
    def _execute_stage_with_timeout(self, stage: str, shared_context: dict) -> ParallelResult:
        """带超时的阶段执行"""
        return self._execute_stage(stage, shared_context)
    
    def _retry_failed(
        self,
        results: dict[str, ParallelResult],
        shared_context: dict,
    ) -> dict[str, ParallelResult]:
        """重试失败阶段"""
        failed_stages = [s for s, r in results.items() if not r.success]
        
        if not failed_stages:
            return results
        
        logger.info(f"重试失败阶段: {failed_stages}")
        
        for attempt in range(self.config.retry_count):
            for stage in failed_stages:
                if stage not in self._executors:
                    continue
                
                logger.info(f"重试阶段 {stage} (第{attempt+1}次)")
                result = self._execute_stage(stage, shared_context)
                results[stage] = result
                
                if result.success:
                    logger.info(f"阶段 {stage} 重试成功")
                    break
        
        return results
    
    def get_results(self) -> dict[str, ParallelResult]:
        """获取所有执行结果"""
        return dict(self._results)
    
    def get_summary(self) -> dict:
        """获取执行摘要"""
        results = self._results
        total = len(results)
        success = sum(1 for r in results.values() if r.success)
        failed = total - success
        
        return {
            "total": total,
            "success": success,
            "failed": failed,
            "stages": {s: r.to_dict() for s, r in results.items()},
        }


def create_stage_executor(
    tool_names: list[str],
    tool_registry: Any,
    working_data: Any,
    mock_mode: bool = False,
    on_step_complete: Callable | None = None,
) -> StageExecutor:
    """
    工厂函数：从工具注册表创建阶段执行器
    
    Args:
        tool_names: 该阶段需要执行的工具名列表
        tool_registry: 工具注册表
        working_data: 工作数据
        mock_mode: 模拟模式
        on_step_complete: 单步完成回调
    
    Returns:
        StageExecutor 函数
    """
    try:
        from ai_test_framework.agent_core.tools.mock_data import MockDataFactory
    except ImportError:
        MockDataFactory = None
    try:
        from ai_test_framework.agent_core.tools.base import ToolResult
    except ImportError:
        # 验证环境下可能没有完整tools模块
        ToolResult = None
    
    def executor(stage: str, shared_context: dict) -> ParallelResult:
        start_time = time.time()
        step_results = []
        errors = []
        
        for tool_name in tool_names:
            try:
                # Mock 模式
                if mock_mode:
                    mock_data = MockDataFactory.get_mock_data(tool_name)
                    if mock_data is not None:
                        result = ToolResult(
                            success=True,
                            data=mock_data,
                            summary=f"✅ [{tool_name}] mock 数据",
                        )
                    else:
                        result = ToolResult(success=False, error=f"无mock数据: {tool_name}")
                else:
                    # 真实执行
                    result = tool_registry.execute(tool_name)
                
                step_results.append({
                    "tool": tool_name,
                    "success": result.success,
                    "summary": result.summary if result.success else result.error,
                })
                
                if not result.success:
                    errors.append(f"{tool_name}: {result.error}")
                
                if on_step_complete:
                    on_step_complete(stage, tool_name, result)
                
            except Exception as e:
                errors.append(f"{tool_name}: {type(e).__name__}: {e}")
                step_results.append({
                    "tool": tool_name,
                    "success": False,
                    "summary": str(e),
                })
        
        duration = time.time() - start_time
        success = len(errors) == 0
        
        return ParallelResult(
            stage=stage,
            success=success,
            data={"steps": step_results},
            error="; ".join(errors) if errors else "",
            duration_seconds=duration,
        )
    
    return executor
