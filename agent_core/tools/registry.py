"""
Tool 注册中心
=============
管理所有可用工具，提供查询和调用接口
"""

from typing import Optional
from .base import BaseTool
from ..exceptions import ToolError, ParameterError


class ToolRegistry:
    """工具注册中心"""
    
    def __init__(self):
        self._tools: dict[str, BaseTool] = {}
    
    def register(self, tool: BaseTool) -> None:
        """注册工具"""
        if tool.name in self._tools:
            raise ValueError(f"工具已存在: {tool.name}")
        self._tools[tool.name] = tool
    
    def get(self, name: str) -> Optional[BaseTool]:
        """获取工具"""
        return self._tools.get(name)
    
    def list_tools(self) -> list[str]:
        """列出所有工具名称"""
        return list(self._tools.keys())
    
    def get_all_functions(self) -> list[dict]:
        """获取所有工具的 OpenAI Function 格式（供 LLM 调用）"""
        return [tool.to_openai_function() for tool in self._tools.values()]
    
    def get_tools_by_stage(self, stage: str) -> list[BaseTool]:
        """按阶段获取工具（S1-S10）"""
        prefix = f"s{stage}_"
        return [t for name, t in self._tools.items() if name.startswith(prefix)]
    
    def execute(self, name: str, **kwargs) -> 'ToolResult':
        """
        执行指定工具
        
        Args:
            name: 工具名称
            **kwargs: 工具参数
            
        Returns:
            ToolResult
        """
        tool = self._tools.get(name)
        if not tool:
            from .base import ToolResult
            return ToolResult(
                success=False,
                error=f"未知工具: {name}，可用工具: {', '.join(self._tools.keys())}"
            )
        
        # 参数校验
        err = tool.validate_params(**kwargs)
        if err:
            from .base import ToolResult
            return ToolResult(success=False, error=err)
        
        try:
            return tool.execute(**kwargs)
        except ParameterError as e:
            from .base import ToolResult
            return ToolResult(success=False, error=str(e))
        except ToolError as e:
            from .base import ToolResult
            return ToolResult(success=False, error=str(e))
        except Exception as e:
            from .base import ToolResult
            return ToolResult(
                success=False,
                error=f"工具 {name} 执行异常: {type(e).__name__}: {e}"
            )
    
    def register_batch(self, tools: list[BaseTool]) -> int:
        """批量注册工具，返回成功数量"""
        count = 0
        for tool in tools:
            try:
                self.register(tool)
                count += 1
            except ValueError:
                pass  # 已存在则跳过
        return count
    
    def __len__(self):
        return len(self._tools)
    
    def __repr__(self):
        return f"<ToolRegistry: {len(self._tools)} tools>"
