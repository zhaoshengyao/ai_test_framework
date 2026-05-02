"""
混合决策提供者
===============
内嵌 LLM 做主流程 + 关键决策点交由外部确认。

工作方式：
1. 正常步骤：内嵌 LLM 自主决策（快速、自动化）
2. 关键决策点：暂停，请求外部确认（安全、可控）

关键决策点触发条件（可配置）：
- 阶段转换（S1→S2, S2→S3...）
- 高风险操作（安全扫描、性能测试）
- 错误恢复（连续失败后重新规划）
- 发布决策（S9 的 release decision）
- 置信度低（LLM 不确定时）
"""

from __future__ import annotations

import time
import logging
from typing import Optional, Callable

from .base import (
    DecisionProvider,
    DecisionResult,
    DecisionContext,
    DecisionMode,
    ConfirmationRequest,
    ConfirmationResponse,
)
from .embedded import EmbeddedLLMProvider
from .external import ExternalAgentProvider

logger = logging.getLogger(__name__)


# 关键决策点定义
CRITICAL_DECISION_POINTS = {
    # 阶段转换点
    "stage_transition": {
        "description": "阶段转换",
        "tools": [
            "s2_generate_strategy",     # S1→S2：需求→策略
            "s3_generate_api_cases",    # S2→S3：策略→用例
            "s4_check_connectivity",    # S3→S4：用例→环境
            "s5_execute_ui_tests",      # S4→S5：环境→执行
        ],
        "auto_approve": False,   # 默认需要确认
    },
    # 高风险操作
    "high_risk": {
        "description": "高风险操作",
        "tools": [
            "s7_run_performance",       # 性能测试（可能影响被测系统）
            "s8_run_security_scan",     # 安全扫描（ZAP主动扫描）
        ],
        "auto_approve": False,
    },
    # 发布决策
    "release_decision": {
        "description": "发布决策",
        "tools": [
            "s9_decide_release",        # 最终发布/不发布决策
        ],
        "auto_approve": False,
    },
    # 错误恢复
    "error_recovery": {
        "description": "错误恢复",
        "trigger": "consecutive_errors >= 2",
        "auto_approve": False,
    },
    # 资源密集操作
    "resource_intensive": {
        "description": "资源密集操作",
        "tools": [
            "s7_analyze_bottleneck",    # 偏相关分析（CPU密集）
            "s8_build_attack_chains",   # 攻击链构建（计算密集）
        ],
        "auto_approve": True,    # 默认自动批准
    },
}


class HybridProvider(DecisionProvider):
    """
    混合决策提供者
    
    适用于：需要 LLM 自动化但又想在关键点保留人工/AI干预
    场景：
    - 生产环境测试，安全扫描需确认
    - S9 发布决策需要人工把关
    - 错误时需要外部Agent协助恢复
    """
    
    def __init__(
        self,
        llm_provider: EmbeddedLLMProvider,
        external_provider: ExternalAgentProvider | None = None,
        critical_points: dict | None = None,
        confirmation_callback: Callable[[ConfirmationRequest], ConfirmationResponse] | None = None,
        default_auto_approve: bool = False,
    ):
        """
        Args:
            llm_provider: 内嵌 LLM 提供者
            external_provider: 外部 Agent 提供者（用于确认）
            critical_points: 自定义关键决策点（覆盖默认）
            confirmation_callback: 确认回调函数（替代 HTTP，更轻量）
            default_auto_approve: 未配置的决策点默认自动批准
        """
        super().__init__()
        self.llm_provider = llm_provider
        self.external_provider = external_provider
        self.critical_points = critical_points or CRITICAL_DECISION_POINTS
        self.confirmation_callback = confirmation_callback
        self.default_auto_approve = default_auto_approve
        
        # 统计
        self._auto_decisions = 0
        self._confirmed_decisions = 0
        self._overridden_decisions = 0
    
    @property
    def mode(self) -> DecisionMode:
        return DecisionMode.HYBRID
    
    def decide(self, context: DecisionContext) -> DecisionResult:
        """
        混合决策
        
        流程：
        1. 内嵌 LLM 做出初步决策
        2. 检查是否需要外部确认
        3. 如需确认，暂停并请求外部
        4. 根据确认结果调整并返回
        """
        self._decision_count += 1
        
        # 1. 内嵌 LLM 先决策
        llm_result = self.llm_provider.decide(context)
        
        # 2. 检查是否有关键决策点
        for point_name, point_config in self.critical_points.items():
            if self._should_confirm(point_name, point_config, context, llm_result):
                # 3. 需要外部确认
                request = ConfirmationRequest(
                    decision_point=point_name,
                    proposed_action=llm_result.thought[:200],
                    tool_name=llm_result.tool_calls[0]["name"] if llm_result.tool_calls else "",
                    tool_args=llm_result.tool_calls[0].get("arguments", {}) if llm_result.tool_calls else {},
                    thought=llm_result.thought,
                    confidence=self._estimate_confidence(context, llm_result),
                    risks=self._assess_risks(point_name, llm_result),
                )
                
                # 4. 请求确认
                response = self._request_confirmation(request)
                
                if not response.approved:
                    # 被拒绝或修改
                    self._overridden_decisions += 1
                    return self._apply_override(llm_result, response)
                
                # 批准，可能修改了参数
                if response.modified_args or response.override_tool:
                    self._overridden_decisions += 1
                    return self._apply_override(llm_result, response)
                
                self._confirmed_decisions += 1
        
        # 不需要确认，直接用 LLM 结果
        self._auto_decisions += 1
        llm_result.provider_name = "hybrid-auto"
        return llm_result
    
    def _should_confirm(
        self,
        point_name: str,
        point_config: dict,
        context: DecisionContext,
        result: DecisionResult,
    ) -> bool:
        """判断是否需要外部确认"""
        # 错误恢复：连续错误 >= 2
        if point_name == "error_recovery":
            return context.consecutive_errors >= 2
        
        # 基于工具名判断
        confirm_tools = point_config.get("tools", [])
        auto_approve = point_config.get("auto_approve", self.default_auto_approve)
        
        if not confirm_tools:
            return False
        
        for tc in result.tool_calls:
            if tc["name"] in confirm_tools:
                return not auto_approve
        
        return False
    
    def _estimate_confidence(self, context: DecisionContext, result: DecisionResult) -> float:
        """估算决策置信度"""
        confidence = 0.8  # 默认较高
        
        # 连续错误降低置信度
        if context.consecutive_errors > 0:
            confidence -= 0.2 * context.consecutive_errors
        
        # 没有工具调用降低置信度
        if not result.tool_calls:
            confidence -= 0.1
        
        return max(0.0, min(1.0, confidence))
    
    def _assess_risks(self, point_name: str, result: DecisionResult) -> list[str]:
        """评估风险"""
        risks = []
        risk_map = {
            "stage_transition": ["阶段转换可能遗漏前置数据"],
            "high_risk": ["可能影响被测系统稳定性", "可能触发安全告警"],
            "release_decision": ["发布决策直接影响上线"],
            "error_recovery": ["恢复策略可能不当"],
            "resource_intensive": ["可能消耗大量计算资源"],
        }
        return risk_map.get(point_name, [])
    
    def _request_confirmation(self, request: ConfirmationRequest) -> ConfirmationResponse:
        """请求外部确认"""
        # 1. 回调函数优先
        if self.confirmation_callback:
            return self.confirmation_callback(request)
        
        # 2. 外部 Provider
        if self.external_provider:
            return self.external_provider.confirm(request)
        
        # 3. 无确认机制，按默认
        return ConfirmationResponse(
            approved=self.default_auto_approve,
            comment="无确认机制，按默认处理",
        )
    
    def _apply_override(self, original: DecisionResult, response: ConfirmationResponse) -> DecisionResult:
        """应用确认覆盖"""
        result = DecisionResult(
            thought=original.thought,
            tool_calls=list(original.tool_calls),
            is_complete=original.is_complete,
            provider_name="hybrid-confirmed",
        )
        
        # 修改参数
        if response.modified_args and result.tool_calls:
            result.tool_calls[0]["arguments"].update(response.modified_args)
            result.thought += f" [参数已修改: {response.comment}]" if response.comment else " [参数已修改]"
        
        # 替换工具
        if response.override_tool and result.tool_calls:
            result.tool_calls[0]["name"] = response.override_tool
            result.thought += f" [工具已替换为: {response.override_tool}]"
        
        if response.comment:
            result.thought += f" [确认备注: {response.comment}]"
        
        return result
    
    def confirm(self, request: ConfirmationRequest) -> ConfirmationResponse:
        """混合模式的确认直接通过外部"""
        if self.external_provider:
            return self.external_provider.confirm(request)
        return ConfirmationResponse(approved=True)
    
    def on_observation(self, tool_name: str, observation: str, success: bool) -> None:
        self.llm_provider.on_observation(tool_name, observation, success)
        if self.external_provider:
            self.external_provider.on_observation(tool_name, observation, success)
    
    def on_error(self, error: str) -> None:
        self.llm_provider.on_error(error)
        if self.external_provider:
            self.external_provider.on_error(error)
    
    def get_stats(self) -> dict:
        stats = super().get_stats()
        stats.update({
            "auto_decisions": self._auto_decisions,
            "confirmed_decisions": self._confirmed_decisions,
            "overridden_decisions": self._overridden_decisions,
            "llm_stats": self.llm_provider.get_stats(),
        })
        if self.external_provider:
            stats["external_stats"] = self.external_provider.get_stats()
        return stats
