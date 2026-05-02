"""
S2 - 测试规划工具集
==================
将 S2 阶段的 4 个模块封装为 BaseTool 子类

工具列表：
- generate_strategy: 根据项目类型和风险等级生成测试策略
- trim_scope: 根据变更级别裁剪测试范围
- rank_priorities: 测试项优先级排序
- estimate_resources: 资源估算
"""

from typing import Any, Optional

from .base import BaseTool, ToolResult


def _import_s2():
    from skills.s2_planning import (
        StrategyGenerator, ScopeTrimmer, PriorityRanker, ResourceEstimator,
    )
    return StrategyGenerator, ScopeTrimmer, PriorityRanker, ResourceEstimator


class GenerateStrategyTool(BaseTool):
    """生成测试策略"""
    
    name = "s2_generate_strategy"
    description = "根据项目类型和风险等级生成测试策略，包括各测试域的启用状态、测试深度和关注点"
    parameters = {
        "type": "object",
        "properties": {
            "project_type": {
                "type": "string",
                "description": "项目类型: internal/external/saas/financial",
                "enum": ["internal", "external", "saas", "financial"]
            },
            "risk_level": {
                "type": "string",
                "description": "风险等级: low/medium/high/critical",
                "enum": ["low", "medium", "high", "critical"]
            }
        },
        "required": ["project_type"]
    }
    
    def execute(self, **kwargs) -> ToolResult:
        try:
            StrategyGenerator, *_ = _import_s2()
            generator = StrategyGenerator()
            project_type = kwargs.get("project_type", "internal")
            risk_level = kwargs.get("risk_level", "medium")
            strategy = generator.generate(project_type, risk_level)
            
            # strategy 是 TestStrategy dataclass
            domains = {}
            if hasattr(strategy, 'domains'):
                domains = {k: {"enabled": v.enabled if hasattr(v, 'enabled') else True,
                                "depth": v.depth if hasattr(v, 'depth') else "standard"}
                           for k, v in (strategy.domains.items() if isinstance(strategy.domains, dict) else [])}
            
            return ToolResult(
                success=True,
                data={"project_type": project_type, "risk_level": risk_level,
                      "domains": domains if domains else "all_enabled"},
                summary=f"测试策略生成完成: {project_type}/{risk_level}"
            )
        except Exception as e:
            return ToolResult(success=False, error=f"策略生成失败: {e}")


class TrimScopeTool(BaseTool):
    """测试范围裁剪"""
    
    name = "s2_trim_scope"
    description = "根据变更级别和策略裁剪测试范围，生成裁剪后的测试范围，支持基于变更 API 和变更页面的精准裁剪"
    parameters = {
        "type": "object",
        "properties": {
            "change_level": {
                "type": "string",
                "description": "变更级别: none/minor/major/critical",
                "enum": ["none", "minor", "major", "critical"]
            },
            "all_requirements": {
                "type": "array",
                "description": "全部需求列表"
            },
            "changed_apis": {
                "type": "array",
                "items": {"type": "string"},
                "description": "变更的 API 路径列表"
            },
            "changed_pages": {
                "type": "array",
                "items": {"type": "string"},
                "description": "变更的页面路径列表"
            }
        },
        "required": ["change_level", "all_requirements"]
    }
    
    def execute(self, **kwargs) -> ToolResult:
        try:
            _, ScopeTrimmer, *_ = _import_s2()
            trimmer = ScopeTrimmer()
            change_level = kwargs.get("change_level", "minor")
            all_reqs = kwargs.get("all_requirements", [])
            changed_apis = kwargs.get("changed_apis")
            changed_pages = kwargs.get("changed_pages")
            
            scope = trimmer.trim(change_level, all_reqs, changed_apis, changed_pages)
            
            included = len(scope.included) if hasattr(scope, 'included') else 0
            excluded = len(scope.excluded) if hasattr(scope, 'excluded') else 0
            
            return ToolResult(
                success=True,
                data={"change_level": change_level,
                      "included_count": included, "excluded_count": excluded},
                summary=f"范围裁剪完成: 纳入 {included} 项 / 排除 {excluded} 项"
            )
        except Exception as e:
            return ToolResult(success=False, error=f"范围裁剪失败: {e}")


class RankPrioritiesTool(BaseTool):
    """测试项优先级排序"""
    
    name = "s2_rank_priorities"
    description = "基于原始优先级、变更关联和风险等因子对测试项进行加权排序"
    parameters = {
        "type": "object",
        "properties": {
            "items": {
                "type": "array",
                "description": "待排序的测试项列表"
            },
            "context": {
                "type": "object",
                "description": "排序上下文信息（变更、风险等因子）"
            }
        },
        "required": ["items"]
    }
    
    def execute(self, **kwargs) -> ToolResult:
        try:
            _, _, PriorityRanker, _ = _import_s2()
            ranker = PriorityRanker()
            items = kwargs.get("items", [])
            context = kwargs.get("context")
            
            ranked = ranker.rank(items, context)
            count = len(ranked) if ranked else 0
            
            return ToolResult(
                success=True,
                data={"total_items": count, "top_priority": str(ranked[0]) if ranked else "none"},
                summary=f"优先级排序完成: {count} 项"
            )
        except Exception as e:
            return ToolResult(success=False, error=f"优先级排序失败: {e}")


class EstimateResourcesTool(BaseTool):
    """资源估算"""
    
    name = "s2_estimate_resources"
    description = "估算各测试域的执行时间，考虑并行优化，返回资源估算结果"
    parameters = {
        "type": "object",
        "properties": {
            "case_counts": {
                "type": "object",
                "description": "各域的用例数量，如 {\"api\": 50, \"ui\": 30, \"perf\": 5, \"security\": 10}"
            },
            "custom_avg_time": {
                "type": "object",
                "description": "自定义各域平均执行时间（秒）"
            },
            "custom_parallelism": {
                "type": "object",
                "description": "自定义各域并行度"
            }
        },
        "required": ["case_counts"]
    }
    
    def execute(self, **kwargs) -> ToolResult:
        try:
            _, _, _, ResourceEstimator = _import_s2()
            estimator = ResourceEstimator()
            case_counts = kwargs.get("case_counts", {})
            
            estimate = estimator.estimate(
                case_counts,
                custom_avg_time=kwargs.get("custom_avg_time"),
                custom_parallelism=kwargs.get("custom_parallelism"),
            )
            
            total_time = estimate.total_time if hasattr(estimate, 'total_time') else 0
            parallel_time = estimate.parallel_time if hasattr(estimate, 'parallel_time') else 0
            
            return ToolResult(
                success=True,
                data={"total_time_seconds": total_time, "parallel_time_seconds": parallel_time,
                      "case_counts": case_counts},
                summary=f"资源估算完成: 串行 {total_time}s / 并行 {parallel_time}s"
            )
        except Exception as e:
            return ToolResult(success=False, error=f"资源估算失败: {e}")


def get_s2_tools() -> list[BaseTool]:
    """获取 S2 阶段所有工具实例"""
    return [
        GenerateStrategyTool(),
        TrimScopeTool(),
        RankPrioritiesTool(),
        EstimateResourcesTool(),
    ]
