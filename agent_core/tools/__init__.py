"""
Tool 模块
=========
S1-S10 工具集 + 额外工具，统一注册入口
"""

from .base import BaseTool, ToolResult
from .registry import ToolRegistry

# 各阶段工具的获取函数
from .s1_tools import get_s1_tools
from .s2_tools import get_s2_tools
from .s3_tools import get_s3_tools
from .s4_tools import get_s4_tools
from .s5_tools import get_s5_tools
from .s6_tools import get_s6_tools
from .s7_tools import get_s7_tools
from .s8_tools import get_s8_tools
from .s9_tools import get_s9_tools
from .s10_tools import get_s10_tools
from .extra_tools import get_extra_tools


def register_all_tools(registry: ToolRegistry) -> dict:
    """
    向注册中心注册所有工具
    
    Args:
        registry: ToolRegistry 实例
        
    Returns:
        dict: 各阶段注册统计 {"s1": 6, "s2": 4, ..., "total": 44}
    """
    stats = {}
    
    stage_loaders = [
        ("s1", get_s1_tools),
        ("s2", get_s2_tools),
        ("s3", get_s3_tools),
        ("s4", get_s4_tools),
        ("s5", get_s5_tools),
        ("s6", get_s6_tools),
        ("s7", get_s7_tools),
        ("s8", get_s8_tools),
        ("s9", get_s9_tools),
        ("s10", get_s10_tools),
        ("extra", get_extra_tools),
    ]
    
    total = 0
    for stage_name, loader in stage_loaders:
        try:
            tools = loader()
            count = registry.register_batch(tools)
            stats[stage_name] = count
            total += count
        except Exception as e:
            stats[stage_name] = f"ERROR: {e}"
    
    stats["total"] = total
    return stats


__all__ = [
    # 基类
    "BaseTool", "ToolResult",
    # 注册中心
    "ToolRegistry",
    # 阶段加载器
    "get_s1_tools", "get_s2_tools", "get_s3_tools", "get_s4_tools",
    "get_s5_tools", "get_s6_tools", "get_s7_tools", "get_s8_tools",
    "get_s9_tools", "get_s10_tools", "get_extra_tools",
    # 全量注册
    "register_all_tools",
]
