"""
Tool 基类与结果定义
==================
兼容 OpenAI Function Calling 格式的工具抽象层
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Optional


@dataclass
class ToolResult:
    """工具执行结果"""
    success: bool
    data: Any = None
    error: str = ""
    summary: str = ""  # 给 LLM 看的简短摘要
    artifacts: dict = field(default_factory=dict)  # 附件信息（文件路径等）

    def to_observation(self) -> str:
        """转换为 ReAct Observation 文本
        
        优化：截断到 300 字符（与对话历史截断对齐），避免先产出500再被截到300的无意义开销。
        完整数据已存储在 WorkingData 中，LLM 不需要看到全部细节。
        artifacts 和 error 也做截断，防止大字典/长堆栈进对话历史。
        """
        import json
        
        if self.success:
            parts = [f"[OK] {self.summary}"] if self.summary else ["[OK] 执行成功"]
            if self.data is not None:
                try:
                    data_str = json.dumps(self.data, ensure_ascii=False, indent=2)
                    # 截断过长的输出（300字符，与对话历史 observation 截断对齐）
                    if len(data_str) > 300:
                        data_str = data_str[:300] + "\n...(数据已截断，完整数据存储在工作数据中)"
                    parts.append(data_str)
                except (TypeError, ValueError):
                    data_str = str(self.data)
                    if len(data_str) > 300:
                        data_str = data_str[:300] + "..."
                    parts.append(data_str)
            if self.artifacts:
                # 截断 artifacts 字典序列化，防止大字典进对话历史
                try:
                    art_str = json.dumps(self.artifacts, ensure_ascii=False)
                    if len(art_str) > 150:
                        art_str = art_str[:150] + "..."
                    parts.append(f"产出文件: {art_str}")
                except (TypeError, ValueError):
                    parts.append(f"产出文件: (无法序列化)")
            return "\n".join(parts)
        else:
            # 截断 error，防止完整堆栈跟踪进对话历史
            truncated_error = self.error[:200] if len(self.error) > 200 else self.error
            if len(self.error) > 200:
                truncated_error += "..."
            return f"[FAIL] 执行失败: {truncated_error}"


class BaseTool(ABC):
    """
    工具基类
    
    所有 S1-S10 工具和额外工具都继承此类。
    自动兼容 OpenAI Function Calling 格式。
    """
    
    # 子类必须定义
    name: str = ""
    description: str = ""
    parameters: dict = {}  # JSON Schema 格式
    
    def __init__(self):
        assert self.name, f"{self.__class__.__name__} 必须定义 name"
        assert self.description, f"{self.__class__.__name__} 必须定义 description"
    
    @abstractmethod
    def execute(self, **kwargs) -> ToolResult:
        """
        执行工具逻辑
        
        Args:
            **kwargs: 工具参数，与 parameters JSON Schema 对应
            
        Returns:
            ToolResult 执行结果
        """
        ...
    
    def to_openai_function(self) -> dict:
        """
        转换为 OpenAI Function Calling 格式
        
        Returns:
            dict: {"type": "function", "function": {"name", "description", "parameters"}}
        """
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.parameters,
            }
        }
    
    def validate_params(self, **kwargs) -> Optional[str]:
        """
        参数校验（可选覆写）
        
        注意：依赖注入系统（ToolDependencyManager.inject()）会从 WorkingData
        自动填充参数，这些参数可能不在工具 schema 的 properties 中声明。
        因此只校验 required 参数是否存在，不再拒绝"未知参数"——
        未在 schema 中声明的参数会被 execute() 的 **kwargs 安静接收。
        
        Returns:
            错误信息，None 表示校验通过
        """
        required = self.parameters.get("required", [])
        
        for req_param in required:
            if req_param not in kwargs or kwargs[req_param] is None:
                return f"缺少必需参数: {req_param}"
        
        return None
    
    def __repr__(self):
        return f"<Tool:{self.name}>"
