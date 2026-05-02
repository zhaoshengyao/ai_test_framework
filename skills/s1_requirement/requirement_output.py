"""
S1.6 - 需求输出器
==================
将S1分析结果写入共享数据层，初始化manifest
"""

import json
from pathlib import Path
from typing import Optional

from shared import write_shared
from .config_parser import ProjectConfig
from .requirement_extractor import StructuredRequirement, RequirementExtractor
from .weight_configurator import WeightConfigResult
from .change_analyzer import ChangeAnalysisResult


class RequirementOutput:
    """
    S1.6 需求输出器
    将S1阶段所有分析结果序列化写入shared目录
    """

    def output(
        self,
        config: ProjectConfig,
        requirements: list[StructuredRequirement],
        weight_config: WeightConfigResult,
        change_analysis: Optional[ChangeAnalysisResult] = None,
    ) -> dict:
        """
        输出S1阶段所有结果到共享数据层

        输出文件：
        - requirement_summary.json  需求统计摘要
        - evaluation_weights.json   评估权重配置
        - requirements.json         完整需求列表
        - project_config.json       项目配置
        - manifest.json             流程状态清单（初始化）

        Returns:
            输出文件路径字典
        """
        output_files = {}

        # 1. requirement_summary.json
        extractor = RequirementExtractor()
        extractor.requirements = requirements
        summary = extractor.get_summary()
        summary["project_name"] = config.project_name
        summary["project_type"] = config.project_type
        summary["version"] = config.version
        output_files["requirement_summary"] = write_shared("requirement_summary.json", summary)

        # 2. evaluation_weights.json
        weights_data = {
            "project_type": config.project_type,
            "source": weight_config.source,
            "weights": weight_config.weights.to_dict(),
            "is_valid": weight_config.is_valid,
        }
        output_files["evaluation_weights"] = write_shared("evaluation_weights.json", weights_data)

        # 3. requirements.json
        reqs_data = [self._requirement_to_dict(r) for r in requirements]
        output_files["requirements"] = write_shared("requirements.json", reqs_data)

        # 4. project_config.json
        config_data = self._config_to_dict(config)
        output_files["project_config"] = write_shared("project_config.json", config_data)

        # 5. manifest.json（初始化）
        manifest = {
            "project_name": config.project_name,
            "version": config.version,
            "current_stage": "S1",
            "stages": {
                "S1": {"status": "completed", "output": list(output_files.keys())},
                "S2": {"status": "pending"},
                "S3": {"status": "pending"},
                "S4": {"status": "pending"},
                "S5": {"status": "pending"},
                "S6": {"status": "pending"},
                "S7": {"status": "pending"},
                "S8": {"status": "pending"},
                "S9": {"status": "pending"},
                "S10": {"status": "pending"},
            },
        }
        if change_analysis:
            manifest["change_analysis"] = {
                "change_level": change_analysis.change_level.value,
                "regression_risk": change_analysis.regression_risk.value,
                "recommended_scope": change_analysis.recommended_scope,
            }
        output_files["manifest"] = write_shared("manifest.json", manifest)

        return output_files

    def _requirement_to_dict(self, req: StructuredRequirement) -> dict:
        """需求对象转字典"""
        return {
            "req_id": req.req_id,
            "title": req.title,
            "priority": req.priority.value,
            "category": req.category.value,
            "source": req.source.value,
            "acceptance_criteria": req.acceptance_criteria,
            "related_apis": req.related_apis,
            "related_pages": req.related_pages,
            "description": req.description,
        }

    def _config_to_dict(self, config: ProjectConfig) -> dict:
        """配置对象转字典"""
        return {
            "project_name": config.project_name,
            "project_type": config.project_type,
            "version": config.version,
            "target": {
                "base_url": config.target.base_url,
                "frontend_url": config.target.frontend_url,
                "api_doc_url": config.target.api_doc_url,
                "api_doc_type": config.target.api_doc_type,
                "ssh_host": config.target.ssh_host,
                "ssh_port": config.target.ssh_port,
            },
            "tech_stack": {
                "frontend": config.tech_stack.frontend,
                "backend": config.tech_stack.backend,
                "database": config.tech_stack.database,
                "api_style": config.tech_stack.api_style,
            },
            "tools": {
                "ui_tool": config.tools.ui_tool,
                "api_tool": config.tools.api_tool,
                "perf_tool": config.tools.perf_tool,
                "security_tool": config.tools.security_tool,
                "jmeter_path": config.tools.jmeter_path,
                "zap_path": config.tools.zap_path,
            },
            "auth": {
                "method": config.auth.method,
                "login_url": config.auth.login_url,
                "token_path": config.auth.token_path,
                "roles": config.auth.roles,
            },
        }
