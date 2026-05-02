"""
S8 - 安全测试工具集
==================
将 S8 阶段的 4 个模块封装为 BaseTool 子类

工具列表：
- run_security_scan: ZAP API 模式驱动安全扫描
- detect_business_vulns: 6 类业务安全检测
- filter_false_positives: 三级误报过滤
- build_attack_chains: 攻击链智能构建
"""

from typing import Any, Optional

from .base import BaseTool, ToolResult


def _import_s8():
    from skills.s8_security import (
        ZAPController, BusinessSecurityEngine, FalsePositiveFilter, AttackChainBuilder,
    )
    return ZAPController, BusinessSecurityEngine, FalsePositiveFilter, AttackChainBuilder


class RunSecurityScanTool(BaseTool):
    """ZAP 安全扫描"""
    
    name = "s8_run_security_scan"
    description = "通过 ZAP API 模式驱动安全扫描，包括 Spider 爬虫、主动/被动扫描和告警获取"
    parameters = {
        "type": "object",
        "properties": {
            "base_url": {
                "type": "string",
                "description": "目标系统基础 URL"
            },
            "scan_types": {
                "type": "array",
                "items": {"type": "string"},
                "description": "扫描类型: spider/active/passive"
            },
            "auth_config": {
                "type": "object",
                "description": "认证配置"
            },
            "context_name": {
                "type": "string",
                "description": "ZAP Context 名称"
            },
            "zap_path": {
                "type": "string",
                "description": "ZAP 安装路径"
            },
            "timeout": {
                "type": "integer",
                "description": "ZAP 启动超时时间（秒），默认 120"
            }
        },
        "required": ["base_url"]
    }
    
    def execute(self, **kwargs) -> ToolResult:
        try:
            ZAPController, *_ = _import_s8()
            controller = ZAPController()
            
            # 启动 ZAP
            zap_path = kwargs.get("zap_path", "")
            timeout = kwargs.get("timeout", 120)
            started = controller.start_zap(timeout=timeout)
            
            if not started:
                return ToolResult(
                    success=False,
                    error="ZAP 启动失败，请检查 ZAP 是否已安装或路径是否正确"
                )
            
            # 构建扫描配置
            from skills.s8_security import ZAPScanConfig
            config = ZAPScanConfig(
                target_url=kwargs.get("base_url", ""),
                context_name=kwargs.get("context_name", "default"),
                scan_types=kwargs.get("scan_types", ["spider", "active", "passive"]),
            )
            
            result = controller.run_full_scan(config)
            
            alert_count = len(result.alerts) if hasattr(result, 'alerts') else 0
            high_alerts = sum(1 for a in result.alerts if hasattr(a, 'risk') and str(a.risk) in ('high', '3')) if hasattr(result, 'alerts') else 0
            
            return ToolResult(
                success=True,
                data={"total_alerts": alert_count, "high_alerts": high_alerts},
                summary=f"安全扫描完成: {alert_count} 个告警（高危 {high_alerts}）"
            )
        except Exception as e:
            return ToolResult(success=False, error=f"安全扫描失败: {e}")


class DetectBusinessVulnsTool(BaseTool):
    """业务安全检测"""
    
    name = "s8_detect_business_vulns"
    description = "执行 6 类业务安全检测：IDOR 多角色越权、价格篡改语义识别、ID 枚举响应差异、验证码绕过、限流缺失、敏感数据泄露"
    parameters = {
        "type": "object",
        "properties": {
            "endpoints": {
                "type": "array",
                "description": "API 端点列表"
            },
            "focus_areas": {
                "type": "array",
                "items": {"type": "string"},
                "description": "安全关注区域列表（idor/price_tampering/id_enumeration/captcha_bypass/rate_limit/sensitive_data）"
            },
            "auth_sessions": {
                "type": "object",
                "description": "多角色认证会话（用于 IDOR 检测）"
            }
        },
        "required": ["endpoints"]
    }
    
    def execute(self, **kwargs) -> ToolResult:
        try:
            _, BusinessSecurityEngine, *_ = _import_s8()
            engine = BusinessSecurityEngine()
            
            endpoints = kwargs.get("endpoints", [])
            focus_areas = kwargs.get("focus_areas")
            
            vulns = engine.scan_all(endpoints, focus_areas)
            
            vuln_count = len(vulns) if vulns else 0
            high_count = sum(1 for v in vulns if hasattr(v, 'severity') and str(v.severity) == 'high') if vulns else 0
            
            return ToolResult(
                success=True,
                data={"total_vulns": vuln_count, "high_severity": high_count},
                summary=f"业务安全检测完成: {vuln_count} 个漏洞（高危 {high_count}）"
            )
        except Exception as e:
            return ToolResult(success=False, error=f"业务安全检测失败: {e}")


class FilterFalsePositivesTool(BaseTool):
    """三级误报过滤"""
    
    name = "s8_filter_false_positives"
    description = "通过三级过滤机制（L1 规则过滤 + L2 HTTP 重放验证 + L3 多维度置信度评分）减少安全扫描误报"
    parameters = {
        "type": "object",
        "properties": {
            "alerts": {
                "type": "array",
                "description": "原始安全告警列表（由 ZAP 扫描或业务安全检测产出）"
            },
            "enable_replay": {
                "type": "boolean",
                "description": "是否启用 L2 重放验证，默认 true"
            },
            "enable_confidence": {
                "type": "boolean",
                "description": "是否启用 L3 置信度评分，默认 true"
            }
        },
        "required": ["alerts"]
    }
    
    def execute(self, **kwargs) -> ToolResult:
        try:
            _, _, FalsePositiveFilter, _ = _import_s8()
            filter_ = FalsePositiveFilter()
            
            alerts = kwargs.get("alerts", [])
            enable_replay = kwargs.get("enable_replay", True)
            enable_confidence = kwargs.get("enable_confidence", True)
            
            filtered = filter_.filter(
                alerts,
                enable_replay=enable_replay,
                enable_confidence=enable_confidence,
            )
            
            total = len(alerts)
            filtered_count = len(filtered) if filtered else 0
            removed = total - filtered_count
            
            return ToolResult(
                success=True,
                data={"original_count": total, "filtered_count": filtered_count,
                      "removed_false_positives": removed},
                summary=f"误报过滤完成: {total} → {filtered_count}（移除 {removed} 个误报）"
            )
        except Exception as e:
            return ToolResult(success=False, error=f"误报过滤失败: {e}")


class BuildAttackChainsTool(BaseTool):
    """攻击链智能构建"""
    
    name = "s8_build_attack_chains"
    description = "将多个独立漏洞串联为攻击链，评估组合风险，支持基于模板和自动发现攻击路径"
    parameters = {
        "type": "object",
        "properties": {
            "vulnerabilities": {
                "type": "array",
                "description": "漏洞列表（由误报过滤后的结果）"
            }
        },
        "required": ["vulnerabilities"]
    }
    
    def execute(self, **kwargs) -> ToolResult:
        try:
            _, _, _, AttackChainBuilder = _import_s8()
            builder = AttackChainBuilder()
            
            vulns = kwargs.get("vulnerabilities", [])
            
            chains = builder.build_chains(vulns)
            risk_assessment = builder.assess_combined_risk(chains)
            
            chain_count = len(chains) if chains else 0
            max_risk = risk_assessment.get("max_combined_risk", 0) if isinstance(risk_assessment, dict) else 0
            
            return ToolResult(
                success=True,
                data={"chain_count": chain_count, "max_combined_risk": max_risk},
                summary=f"攻击链构建完成: {chain_count} 条攻击链，最高组合风险 {max_risk}"
            )
        except Exception as e:
            return ToolResult(success=False, error=f"攻击链构建失败: {e}")


def get_s8_tools() -> list[BaseTool]:
    """获取 S8 阶段所有工具实例"""
    return [
        RunSecurityScanTool(),
        DetectBusinessVulnsTool(),
        FilterFalsePositivesTool(),
        BuildAttackChainsTool(),
    ]
