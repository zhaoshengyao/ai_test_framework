"""
额外工具集
==========
Agent 运行时的辅助工具，不属于 S1-S10 管道

工具列表：
- ask_user: 向用户提问，获取澄清或决策
- analyze_error: 分析错误信息，给出修复建议
- adjust_strategy: 根据中间结果动态调整测试策略
- summarize_progress: 汇总当前执行进度
"""

import json
from typing import Any, Optional

from .base import BaseTool, ToolResult


class AskUserTool(BaseTool):
    """向用户提问"""
    
    name = "ask_user"
    description = "向用户提问，获取澄清、确认或决策。当信息不足或需要人工判断时使用此工具"
    parameters = {
        "type": "object",
        "properties": {
            "question": {
                "type": "string",
                "description": "向用户提出的问题"
            },
            "options": {
                "type": "array",
                "items": {"type": "string"},
                "description": "可选的选项列表"
            },
            "context": {
                "type": "string",
                "description": "提问的上下文说明"
            }
        },
        "required": ["question"]
    }
    
    def execute(self, **kwargs) -> ToolResult:
        # Agent 模式下，这会由 AgentEngine 拦截并转发给用户
        # 在 Pipeline 模式下，使用默认值
        question = kwargs.get("question", "")
        options = kwargs.get("options", [])
        context = kwargs.get("context", "")
        
        return ToolResult(
            success=True,
            data={"question": question, "options": options, "status": "pending_user_response"},
            summary=f"等待用户回答: {question[:100]}"
        )


class AnalyzeErrorTool(BaseTool):
    """分析错误信息"""
    
    name = "analyze_error"
    description = "分析错误信息，给出修复建议和可能的后续操作。当工具执行失败时，可调用此工具分析原因"
    parameters = {
        "type": "object",
        "properties": {
            "error_message": {
                "type": "string",
                "description": "错误信息"
            },
            "error_type": {
                "type": "string",
                "description": "错误类型（如 ConnectionError/Timeout/AssertionError 等）"
            },
            "tool_name": {
                "type": "string",
                "description": "出错的工具名称"
            },
            "context": {
                "type": "object",
                "description": "错误发生时的上下文信息"
            }
        },
        "required": ["error_message"]
    }
    
    def execute(self, **kwargs) -> ToolResult:
        error_msg = kwargs.get("error_message", "")
        error_type = kwargs.get("error_type", "Unknown")
        tool_name = kwargs.get("tool_name", "")
        context = kwargs.get("context", {})
        
        # 基于规则的错误分析和建议
        suggestions = []
        
        error_lower = error_msg.lower()
        
        if "connection" in error_lower or "timeout" in error_lower:
            suggestions.append("检查目标系统是否可达，尝试重新执行连通性检测")
            suggestions.append("如为超时，可考虑增大 timeout 参数")
        elif "auth" in error_lower or "401" in error_lower or "403" in error_lower:
            suggestions.append("检查认证配置是否正确，尝试重新构建认证会话")
            suggestions.append("确认 Token 是否已过期，需要重新获取")
        elif "not found" in error_lower or "404" in error_lower:
            suggestions.append("检查 URL 是否正确，确认 API 端点是否存在")
            suggestions.append("如为 UI 元素，可能需要触发自愈定位")
        elif "assertion" in error_lower or "failed" in error_lower:
            suggestions.append("检查断言条件是否合理，确认预期值是否正确")
            suggestions.append("对比实际响应与预期响应的差异")
        elif "import" in error_lower or "module" in error_lower:
            suggestions.append("检查依赖是否已安装，尝试 pip install")
        else:
            suggestions.append("尝试重新执行该工具")
            suggestions.append("检查输入参数是否正确")
        
        analysis = {
            "error_type": error_type,
            "tool_name": tool_name,
            "suggestions": suggestions,
            "severity": "high" if any(kw in error_lower for kw in ["critical", "fatal", "crash"]) else "medium",
        }
        
        return ToolResult(
            success=True,
            data=analysis,
            summary=f"错误分析完成: {error_type}，{len(suggestions)} 条建议"
        )


class AdjustStrategyTool(BaseTool):
    """动态调整测试策略"""
    
    name = "adjust_strategy"
    description = "根据中间执行结果动态调整测试策略，如跳过失败域、增加重点域的测试深度、调整并行度等"
    parameters = {
        "type": "object",
        "properties": {
            "current_strategy": {
                "type": "object",
                "description": "当前测试策略"
            },
            "execution_feedback": {
                "type": "object",
                "description": "执行反馈信息，包含失败率、超时情况等"
            },
            "adjustment_reason": {
                "type": "string",
                "description": "调整原因说明"
            }
        },
        "required": ["current_strategy", "execution_feedback"]
    }
    
    def execute(self, **kwargs) -> ToolResult:
        strategy = kwargs.get("current_strategy", {})
        feedback = kwargs.get("execution_feedback", {})
        reason = kwargs.get("adjustment_reason", "")
        
        adjustments = []
        
        # 基于反馈的策略调整逻辑
        if isinstance(feedback, dict):
            # 高失败率域：增加深度
            for domain, stats in feedback.items():
                if isinstance(stats, dict):
                    fail_rate = stats.get("fail_rate", 0)
                    if fail_rate > 0.3:
                        adjustments.append(f"{domain}: 失败率 {fail_rate:.0%}，建议增加测试深度")
                    elif fail_rate == 0:
                        adjustments.append(f"{domain}: 全部通过，可考虑降低深度以节省资源")
            
            # 超时域：调整超时或跳过
            timeout_domains = [d for d, s in feedback.items() 
                             if isinstance(s, dict) and s.get("timeout_count", 0) > 3]
            if timeout_domains:
                adjustments.append(f"超时域 {timeout_domains}: 建议增大超时或降低并发度")
        
        return ToolResult(
            success=True,
            data={"adjustments": adjustments, "reason": reason},
            summary=f"策略调整完成: {len(adjustments)} 项调整"
        )


class SummarizeProgressTool(BaseTool):
    """汇总执行进度"""
    
    name = "summarize_progress"
    description = "汇总当前测试执行进度，包括已完成阶段、待执行阶段、错误信息和资源消耗"
    parameters = {
        "type": "object",
        "properties": {
            "working_data": {
                "type": "object",
                "description": "当前工作数据（WorkingData 的 dict 表示）"
            },
            "steps_completed": {
                "type": "integer",
                "description": "已完成的步骤数"
            },
            "errors": {
                "type": "array",
                "items": {"type": "string"},
                "description": "错误信息列表"
            }
        },
        "required": []
    }
    
    def execute(self, **kwargs) -> ToolResult:
        working_data = kwargs.get("working_data", {})
        steps_completed = kwargs.get("steps_completed", 0)
        errors = kwargs.get("errors", [])
        
        # 统计已完成阶段
        completed_stages = []
        stage_fields = {
            "S1": ["project_config"],
            "S2": ["strategy"],
            "S3": ["api_cases"],
            "S4": ["connectivity"],
            "S5": ["ui_results"],
            "S6": ["api_results"],
            "S7": ["perf_results"],
            "S8": ["zap_results"],
            "S9": ["release_decision"],
            "S10": ["report_files"],
        }
        
        if isinstance(working_data, dict):
            for stage, fields in stage_fields.items():
                for f in fields:
                    val = working_data.get(f)
                    if val is not None and val != [] and val != {}:
                        completed_stages.append(stage)
                        break
        
        total_stages = 10
        progress_pct = len(completed_stages) / total_stages * 100
        
        summary_data = {
            "completed_stages": completed_stages,
            "progress_percent": round(progress_pct, 1),
            "steps_completed": steps_completed,
            "errors_count": len(errors),
        }
        
        return ToolResult(
            success=True,
            data=summary_data,
            summary=f"进度汇总: {len(completed_stages)}/{total_stages} 阶段完成 ({progress_pct:.0f}%)"
        )


def get_extra_tools() -> list[BaseTool]:
    """获取额外工具实例"""
    return [
        AskUserTool(),
        AnalyzeErrorTool(),
        AdjustStrategyTool(),
        SummarizeProgressTool(),
    ]
