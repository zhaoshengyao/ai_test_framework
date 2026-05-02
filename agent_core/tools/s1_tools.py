"""
S1 - 需求分析工具集
==================
将 S1 阶段的 6 个模块封装为 BaseTool 子类，供 Agent 动态调用

工具列表：
- parse_config: 解析项目 YAML 配置
- extract_requirements: 从多源提取结构化需求
- classify_project: 项目类型智能分类
- configure_weights: 评估权重配置
- analyze_changes: 版本变更与回归风险分析
- output_requirement: S1 阶段结果输出
"""

import json
from typing import Any, Optional

from .base import BaseTool, ToolResult
from ..context import WorkingData

# 延迟导入，避免循环依赖
def _import_s1():
    from skills.s1_requirement import (
        ConfigParser, RequirementExtractor, ProjectClassifier,
        WeightConfigurator, ChangeAnalyzer, RequirementOutput,
    )
    return ConfigParser, RequirementExtractor, ProjectClassifier, WeightConfigurator, ChangeAnalyzer, RequirementOutput


class ParseConfigTool(BaseTool):
    """解析项目 YAML 配置文件"""
    
    name = "s1_parse_config"
    description = "解析项目 YAML 配置文件，提取项目信息、目标配置、技术栈、工具配置和认证信息"
    parameters = {
        "type": "object",
        "properties": {
            "config_path": {
                "type": "string",
                "description": "YAML 配置文件的路径"
            }
        },
        "required": ["config_path"]
    }
    
    def execute(self, **kwargs) -> ToolResult:
        config_path = kwargs.get("config_path", "")
        try:
            ConfigParser, *_ = _import_s1()
            parser = ConfigParser()
            config = parser.parse(config_path)
            return ToolResult(
                success=True,
                data={"project_name": config.project_name,
                      "base_url": config.target.base_url,
                      "project_type": config.project_type},
                summary=f"成功解析配置文件: {config_path}",
                artifacts={"config_path": config_path}
            )
        except Exception as e:
            return ToolResult(success=False, error=f"解析配置文件失败: {e}")


class ExtractRequirementsTool(BaseTool):
    """从多源提取结构化需求"""
    
    name = "s1_extract_requirements"
    description = "从 API 文档、普通文档和手动配置中提取结构化需求，支持 OpenAPI/Swagger 文档解析和需求合并去重"
    parameters = {
        "type": "object",
        "properties": {
            "api_doc_url": {
                "type": "string",
                "description": "API 文档的 URL 地址"
            },
            "api_doc_type": {
                "type": "string",
                "description": "API 文档类型: openapi 或 swagger",
                "enum": ["openapi", "swagger"]
            },
            "doc_paths": {
                "type": "array",
                "items": {"type": "string"},
                "description": "普通文档的文件路径列表"
            },
            "manual_requirements": {
                "type": "array",
                "items": {"type": "object"},
                "description": "手动配置的需求列表"
            }
        },
        "required": []
    }
    
    def execute(self, **kwargs) -> ToolResult:
        try:
            _, RequirementExtractor, *_ = _import_s1()
            extractor = RequirementExtractor()
            
            api_reqs, doc_reqs, manual_reqs = [], [], []
            
            api_doc_url = kwargs.get("api_doc_url", "")
            if api_doc_url:
                api_doc_type = kwargs.get("api_doc_type", "openapi")
                api_reqs = extractor.extract_from_api_doc(api_doc_url, api_doc_type)
            
            doc_paths = kwargs.get("doc_paths", [])
            if doc_paths:
                doc_reqs = extractor.extract_from_docs(doc_paths)
            
            manual_reqs_raw = kwargs.get("manual_requirements", [])
            if manual_reqs_raw:
                manual_reqs = extractor.extract_from_manual(manual_reqs_raw)
            
            all_reqs = extractor.merge_requirements(api_reqs, doc_reqs, manual_reqs)
            
            return ToolResult(
                success=True,
                data={"total_requirements": len(all_reqs),
                      "api_source_count": len(api_reqs),
                      "doc_source_count": len(doc_reqs),
                      "manual_source_count": len(manual_reqs)},
                summary=f"提取完成: 共 {len(all_reqs)} 条需求（API {len(api_reqs)} / 文档 {len(doc_reqs)} / 手动 {len(manual_reqs)}）"
            )
        except Exception as e:
            return ToolResult(success=False, error=f"需求提取失败: {e}")


class ClassifyProjectTool(BaseTool):
    """项目类型智能分类"""
    
    name = "s1_classify_project"
    description = "根据配置信息和 URL 关键词推断项目类型（内部项目/外部项目/SaaS/金融），生成分类结果和建议"
    parameters = {
        "type": "object",
        "properties": {
            "project_type": {
                "type": "string",
                "description": "手动指定的项目类型: internal/external/saas/financial",
                "enum": ["internal", "external", "saas", "financial"]
            },
            "base_url": {
                "type": "string",
                "description": "项目的基础 URL 地址，用于关键词推断"
            }
        },
        "required": []
    }
    
    def execute(self, **kwargs) -> ToolResult:
        try:
            *_, ProjectClassifier, _, _, _ = _import_s1()
            classifier = ProjectClassifier()
            project_type = kwargs.get("project_type")
            base_url = kwargs.get("base_url", "")
            result = classifier.classify(project_type, base_url)
            
            # result 是 ProjectClassification dataclass
            type_name = result.project_type if hasattr(result, 'project_type') else str(result)
            confidence = result.confidence if hasattr(result, 'confidence') else 1.0
            
            return ToolResult(
                success=True,
                data={"project_type": type_name, "confidence": confidence},
                summary=f"项目分类: {type_name}（置信度 {confidence}）"
            )
        except Exception as e:
            return ToolResult(success=False, error=f"项目分类失败: {e}")


class ConfigureWeightsTool(BaseTool):
    """评估权重配置"""
    
    name = "s1_configure_weights"
    description = "根据手动配置、项目类型预设或默认值配置评估权重（功能/API/性能/安全），支持 4 种项目类型预设"
    parameters = {
        "type": "object",
        "properties": {
            "project_type": {
                "type": "string",
                "description": "项目类型: internal/external/saas/financial",
                "enum": ["internal", "external", "saas", "financial"]
            },
            "manual_weights": {
                "type": "object",
                "description": "手动指定的权重配置，如 {\"functional\": 0.55, \"api\": 0.25, \"performance\": 0.1, \"security\": 0.1}"
            }
        },
        "required": ["project_type"]
    }
    
    def execute(self, **kwargs) -> ToolResult:
        try:
            _, _, _, WeightConfigurator, _, _ = _import_s1()
            configurator = WeightConfigurator()
            project_type = kwargs.get("project_type", "internal")
            manual_weights = kwargs.get("manual_weights")
            result = configurator.configure(manual_weights, project_type)
            
            # result 是 WeightConfigResult
            weights = result.weights if hasattr(result, 'weights') else {}
            
            return ToolResult(
                success=True,
                data={"project_type": project_type, "weights": weights},
                summary=f"权重配置完成: {project_type} → {weights}"
            )
        except Exception as e:
            return ToolResult(success=False, error=f"权重配置失败: {e}")


class AnalyzeChangesTool(BaseTool):
    """版本变更与回归风险分析"""
    
    name = "s1_analyze_changes"
    description = "分析版本变更、API 文档差异，评估回归风险等级，支持新旧版本对比和 API 差异检测"
    parameters = {
        "type": "object",
        "properties": {
            "old_version": {
                "type": "string",
                "description": "旧版本号"
            },
            "new_version": {
                "type": "string",
                "description": "新版本号"
            },
            "old_api_doc": {
                "type": "object",
                "description": "旧版 API 文档（JSON dict 格式）"
            },
            "new_api_doc": {
                "type": "object",
                "description": "新版 API 文档（JSON dict 格式）"
            }
        },
        "required": ["old_version", "new_version"]
    }
    
    def execute(self, **kwargs) -> ToolResult:
        try:
            _, _, _, _, ChangeAnalyzer, _ = _import_s1()
            analyzer = ChangeAnalyzer()
            old_ver = kwargs.get("old_version", "")
            new_ver = kwargs.get("new_version", "")
            
            change_result = analyzer.analyze_version_change(old_ver, new_ver)
            
            # API 差异分析（可选）
            api_diff = None
            old_api = kwargs.get("old_api_doc")
            new_api = kwargs.get("new_api_doc")
            if old_api and new_api:
                api_diff = analyzer.analyze_api_diff(old_api, new_api)
            
            # 回归风险评估
            regression = analyzer.assess_regression_risk(change_result)
            
            result_data = {"change_level": str(change_result) if not hasattr(change_result, '__dict__') else "analyzed"}
            if api_diff:
                result_data["api_diff"] = "detected"
            if regression:
                result_data["regression_risk"] = str(regression) if not hasattr(regression, '__dict__') else "assessed"
            
            return ToolResult(
                success=True,
                data=result_data,
                summary=f"变更分析完成: {old_ver} → {new_ver}"
            )
        except Exception as e:
            return ToolResult(success=False, error=f"变更分析失败: {e}")


class OutputRequirementTool(BaseTool):
    """S1 阶段结果输出"""
    
    name = "s1_output_requirement"
    description = "将 S1 阶段的分析结果（配置、需求、权重、变更分析）序列化输出，初始化 manifest.json"
    parameters = {
        "type": "object",
        "properties": {
            "project_config": {
                "type": "object",
                "description": "项目配置（由 parse_config 产出）"
            },
            "requirements": {
                "type": "array",
                "description": "结构化需求列表（由 extract_requirements 产出）"
            },
            "weight_config": {
                "type": "object",
                "description": "权重配置结果（由 configure_weights 产出）"
            },
            "change_analysis": {
                "type": "object",
                "description": "变更分析结果（由 analyze_changes 产出，可选）"
            },
            "output_dir": {
                "type": "string",
                "description": "输出目录路径"
            }
        },
        "required": ["project_config", "requirements", "weight_config"]
    }
    
    def execute(self, **kwargs) -> ToolResult:
        try:
            _, _, _, _, _, RequirementOutput = _import_s1()
            outputter = RequirementOutput()
            
            result = outputter.output(
                config=kwargs.get("project_config"),
                requirements=kwargs.get("requirements", []),
                weight_config=kwargs.get("weight_config"),
                change_analysis=kwargs.get("change_analysis"),
            )
            
            output_dir = kwargs.get("output_dir", "")
            return ToolResult(
                success=True,
                data=result if isinstance(result, dict) else {"output": "completed"},
                summary="S1 阶段结果输出完成",
                artifacts={"output_dir": output_dir} if output_dir else {}
            )
        except Exception as e:
            return ToolResult(success=False, error=f"S1 输出失败: {e}")


# === 注册函数 ===

def get_s1_tools() -> list[BaseTool]:
    """获取 S1 阶段所有工具实例"""
    return [
        ParseConfigTool(),
        ExtractRequirementsTool(),
        ClassifyProjectTool(),
        ConfigureWeightsTool(),
        AnalyzeChangesTool(),
        OutputRequirementTool(),
    ]
