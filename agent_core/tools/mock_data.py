"""
Mock 数据工厂
=============
为 mock 模式下每个工具提供合理的模拟输出数据

设计思路：
1. 每个工具都有对应的 mock 数据生成器
2. mock 数据结构尽量与真实产出一致
3. 支持基于输入参数的动态 mock（如项目类型不同，输出不同）
4. 模拟成功和失败两种场景
"""

import random
import time
from typing import Any, Optional


class MockDataFactory:
    """Mock 数据工厂"""
    
    @staticmethod
    def mock_s1_parse_config(config_path: str = "") -> dict:
        return {
            "project_name": "测试项目",
            "base_url": "https://api.example.com",
            "project_type": "internal",
            "tech_stack": ["Python", "Vue3", "PostgreSQL"],
            "api_doc_url": "https://api.example.com/docs",
            "api_doc_type": "openapi",
        }
    
    @staticmethod
    def mock_s1_extract_requirements() -> dict:
        return {
            "total_requirements": 12,
            "api_source_count": 8,
            "doc_source_count": 2,
            "manual_source_count": 2,
            "requirements": [
                {"req_id": "REQ-001", "title": "用户登录", "priority": "P0", "category": "functional"},
                {"req_id": "REQ-002", "title": "用户注册", "priority": "P0", "category": "functional"},
                {"req_id": "REQ-003", "title": "商品列表", "priority": "P1", "category": "functional"},
                {"req_id": "REQ-004", "title": "订单创建", "priority": "P0", "category": "functional"},
                {"req_id": "REQ-005", "title": "支付接口", "priority": "P0", "category": "integration"},
                {"req_id": "REQ-006", "title": "数据报表", "priority": "P2", "category": "functional"},
                {"req_id": "REQ-007", "title": "权限管理", "priority": "P1", "category": "security"},
                {"req_id": "REQ-008", "title": "消息通知", "priority": "P2", "category": "functional"},
            ],
        }
    
    @staticmethod
    def mock_s1_classify_project(project_type: str = "", base_url: str = "") -> dict:
        ptype = project_type or "internal"
        confidence = 0.95 if project_type else 0.78
        return {
            "project_type": ptype,
            "confidence": confidence,
            "suggested_weights": {
                "internal": {"functional": 0.55, "api": 0.25, "performance": 0.10, "security": 0.10},
                "external": {"functional": 0.40, "api": 0.25, "performance": 0.15, "security": 0.20},
                "saas": {"functional": 0.35, "api": 0.20, "performance": 0.25, "security": 0.20},
                "financial": {"functional": 0.30, "api": 0.20, "performance": 0.20, "security": 0.30},
            }.get(ptype, {"functional": 0.55, "api": 0.25, "performance": 0.10, "security": 0.10}),
        }
    
    @staticmethod
    def mock_s1_configure_weights(project_type: str = "internal") -> dict:
        return {
            "project_type": project_type,
            "weights": {
                "internal": {"functional": 0.55, "api": 0.25, "performance": 0.10, "security": 0.10},
                "external": {"functional": 0.40, "api": 0.25, "performance": 0.15, "security": 0.20},
                "saas": {"functional": 0.35, "api": 0.20, "performance": 0.25, "security": 0.20},
                "financial": {"functional": 0.30, "api": 0.20, "performance": 0.20, "security": 0.30},
            }.get(project_type, {"functional": 0.55, "api": 0.25, "performance": 0.10, "security": 0.10}),
        }
    
    @staticmethod
    def mock_s1_analyze_changes(old_version: str = "1.0", new_version: str = "1.1") -> dict:
        return {
            "old_version": old_version,
            "new_version": new_version,
            "change_level": "minor",
            "regression_risk": "medium",
            "changed_apis": ["/api/users", "/api/orders"],
            "new_apis": ["/api/notifications"],
            "deprecated_apis": [],
        }
    
    @staticmethod
    def mock_s1_output_requirement() -> dict:
        return {"output": "completed", "manifest_path": "./output/s1_manifest.json"}
    
    # ===== S2 =====
    
    @staticmethod
    def mock_s2_generate_strategy(project_type: str = "internal") -> dict:
        return {
            "strategy_type": "full_coverage" if project_type == "financial" else "risk_based",
            "test_domains": ["functional", "api", "performance", "security"],
            "estimated_cases": {
                "functional": 45,
                "api": 120,
                "performance": 8,
                "security": 15,
            },
            "priority_order": ["P0", "P1", "P2"],
        }
    
    @staticmethod
    def mock_s2_trim_scope() -> dict:
        return {
            "included_domains": ["functional", "api", "performance", "security"],
            "excluded_domains": [],
            "total_cases": 188,
            "estimated_hours": 4.5,
        }
    
    @staticmethod
    def mock_s2_rank_priorities() -> dict:
        return {
            "ranked_requirements": [
                {"req_id": "REQ-001", "rank": 1, "priority": "P0"},
                {"req_id": "REQ-002", "rank": 2, "priority": "P0"},
            ],
        }
    
    @staticmethod
    def mock_s2_estimate_resources() -> dict:
        return {
            "estimated_duration_hours": 4.5,
            "parallel_workers": 3,
            "memory_requirement_mb": 2048,
            "tool_requirements": ["playwright", "jmeter", "zap"],
        }
    
    # ===== S3 =====
    
    @staticmethod
    def mock_s3_parse_openapi() -> dict:
        return {
            "title": "测试项目API",
            "version": "1.0.0",
            "endpoints_count": 15,
            "schemas_count": 8,
            "crud_groups": [
                {"resource": "users", "operations": ["create", "read", "update", "delete"]},
                {"resource": "orders", "operations": ["create", "read", "update"]},
                {"resource": "products", "operations": ["read", "list"]},
            ],
        }
    
    @staticmethod
    def mock_s3_generate_api_cases() -> dict:
        return {
            "total_cases": 120,
            "crud_chains": 8,
            "standalone_cases": 45,
            "negative_cases": 35,
            "boundary_cases": 32,
            "cases_preview": [
                {"case_id": "API-001", "method": "POST", "path": "/api/users", "name": "创建用户-正常"},
                {"case_id": "API-002", "method": "GET", "path": "/api/users/{id}", "name": "查询用户-正常"},
                {"case_id": "API-003", "method": "POST", "path": "/api/users", "name": "创建用户-参数缺失"},
            ],
        }
    
    @staticmethod
    def mock_s3_generate_ui_cases() -> dict:
        return {
            "total_cases": 45,
            "page_coverage": 6,
            "cases_preview": [
                {"case_id": "UI-001", "page": "/login", "name": "登录流程-正常登录"},
                {"case_id": "UI-002", "page": "/login", "name": "登录流程-错误密码"},
                {"case_id": "UI-003", "page": "/register", "name": "注册流程-正常注册"},
            ],
        }
    
    @staticmethod
    def mock_s3_generate_perf_cases() -> dict:
        return {
            "total_scenarios": 8,
            "scenarios": [
                {"name": "登录接口-基准负载", "threads": 50, "duration": 300},
                {"name": "登录接口-峰值负载", "threads": 200, "duration": 120},
                {"name": "订单接口-基准负载", "threads": 30, "duration": 300},
                {"name": "混合场景-真实比例", "threads": 100, "duration": 600},
            ],
        }
    
    @staticmethod
    def mock_s3_generate_security_cases() -> dict:
        return {
            "total_checks": 15,
            "categories": {
                "injection": 4,
                "auth_bypass": 3,
                "idor": 4,
                "data_exposure": 4,
            },
        }
    
    @staticmethod
    def mock_s3_validate_cases() -> dict:
        return {
            "valid": True,
            "total_validated": 188,
            "coverage_percent": 92.5,
            "warnings": ["部分边界值用例缺失"],
        }
    
    # ===== S4 =====
    
    @staticmethod
    def mock_s4_check_connectivity() -> dict:
        return {
            "status": "reachable",
            "endpoints_checked": 15,
            "reachable_count": 15,
            "unreachable_count": 0,
            "avg_latency_ms": 45,
        }
    
    @staticmethod
    def mock_s4_prebuild_auth() -> dict:
        return {
            "auth_type": "bearer",
            "tokens_count": 3,
            "roles": ["admin", "user", "guest"],
            "expires_in": 3600,
        }
    
    @staticmethod
    def mock_s4_check_health() -> dict:
        return {
            "status": "healthy",
            "response_time_ms": 32,
            "database": "connected",
            "cache": "connected",
        }
    
    # ===== S5 =====
    
    @staticmethod
    def mock_s5_locate_element() -> dict:
        return {
            "locator_type": "css",
            "locator_value": "#login-button",
            "confidence": 0.95,
            "healed": False,
        }
    
    @staticmethod
    def mock_s5_heal_locator() -> dict:
        return {
            "original_locator": "//button[@id='login-btn']",
            "healed_locator": "css=#login-button",
            "heal_method": "vue3_runtime",
            "confidence": 0.88,
        }
    
    @staticmethod
    def mock_s5_execute_ui_tests() -> dict:
        return {
            "total_cases": 45,
            "passed": 41,
            "failed": 3,
            "skipped": 1,
            "pass_rate": 0.911,
            "duration_seconds": 120.5,
            "healed_locators": 2,
            "failures": [
                {"case_id": "UI-015", "error": "元素未找到: #profile-menu", "severity": "P2"},
                {"case_id": "UI-028", "error": "超时: 页面加载超过30s", "severity": "P1"},
                {"case_id": "UI-042", "error": "断言失败: 期望状态码200，实际404", "severity": "P0"},
            ],
        }
    
    # ===== S6 =====
    
    @staticmethod
    def mock_s6_build_request() -> dict:
        return {"request_built": True, "method": "POST", "url": "/api/users"}
    
    @staticmethod
    def mock_s6_execute_api_tests() -> dict:
        return {
            "total_cases": 120,
            "passed": 112,
            "failed": 5,
            "skipped": 3,
            "pass_rate": 0.933,
            "duration_seconds": 85.2,
            "crud_chain_results": {
                "users_crud": {"status": "completed", "steps_passed": 4},
                "orders_crud": {"status": "completed", "steps_passed": 3},
            },
            "failures": [
                {"case_id": "API-045", "path": "/api/orders", "error": "500 Internal Server Error"},
                {"case_id": "API-078", "path": "/api/payments", "error": "连接超时"},
            ],
        }
    
    @staticmethod
    def mock_s6_evaluate_assertions() -> dict:
        return {
            "total_assertions": 240,
            "passed": 228,
            "failed": 12,
            "pass_rate": 0.95,
        }
    
    @staticmethod
    def mock_s6_manage_auth() -> dict:
        return {"action": "refresh", "new_token": "mock_token_xxx", "status": "success"}
    
    # ===== S7 =====
    
    @staticmethod
    def mock_s7_generate_jmx() -> dict:
        return {
            "jmx_path": "./output/perf_test_plan.jmx",
            "thread_groups": 4,
            "samplers": 12,
        }
    
    @staticmethod
    def mock_s7_run_performance() -> dict:
        return {
            "scenarios_executed": 4,
            "total_samples": 15000,
            "duration_seconds": 900,
            "summary": {
                "login_baseline": {"avg_rt": 120, "p95": 350, "error_rate": 0.002, "throughput": 45.2},
                "login_peak": {"avg_rt": 380, "p95": 1200, "error_rate": 0.015, "throughput": 165.8},
                "order_baseline": {"avg_rt": 200, "p95": 550, "error_rate": 0.005, "throughput": 28.5},
                "mixed_realistic": {"avg_rt": 180, "p95": 480, "error_rate": 0.008, "throughput": 85.3},
            },
        }
    
    @staticmethod
    def mock_s7_analyze_stability() -> dict:
        return {
            "warmup_detected": True,
            "warmup_samples": 1200,
            "steady_state_samples": 13800,
            "cv_results": {
                "login_baseline": {"cv": 0.12, "stable": True},
                "login_peak": {"cv": 0.35, "stable": False},
                "order_baseline": {"cv": 0.18, "stable": True},
                "mixed_realistic": {"cv": 0.15, "stable": True},
            },
            "unstable_scenarios": ["login_peak"],
        }
    
    @staticmethod
    def mock_s7_analyze_bottleneck() -> dict:
        return {
            "correlation_matrix": {
                "avg_rt_vs_error_rate": 0.82,
                "avg_rt_vs_throughput": -0.75,
                "threads_vs_avg_rt": 0.91,
            },
            "bottlenecks": [
                {
                    "scenario": "login_peak",
                    "metric": "avg_rt",
                    "correlated_with": "threads",
                    "partial_r": 0.88,
                    "vif": 2.3,
                    "is_spurious": False,
                    "conclusion": "线程数是平均响应时间的主要影响因素",
                },
            ],
            "spurious_correlations": [],
        }
    
    # ===== S8 =====
    
    @staticmethod
    def mock_s8_run_security_scan() -> dict:
        return {
            "scan_status": "completed",
            "total_alerts": 25,
            "high": 3,
            "medium": 8,
            "low": 14,
            "info": 0,
            "scan_duration_seconds": 300,
            "top_alerts": [
                {"alert": "Cross Site Scripting (Reflected)", "risk": "high", "url": "/api/search"},
                {"alert": "SQL Injection", "risk": "high", "url": "/api/users"},
                {"alert": "Path Traversal", "risk": "high", "url": "/api/files"},
            ],
        }
    
    @staticmethod
    def mock_s8_detect_business_vulns() -> dict:
        return {
            "total_vulnerabilities": 6,
            "vulnerabilities": [
                {"type": "idor", "name": "IDOR越权-订单查询", "severity": "high", "endpoint": "/api/orders/{id}"},
                {"type": "price_tampering", "name": "价格篡改-下单接口", "severity": "high", "endpoint": "/api/orders"},
                {"type": "id_enumeration", "name": "ID枚举-用户查询", "severity": "medium", "endpoint": "/api/users/{id}"},
                {"type": "captcha_bypass", "name": "验证码绕过-登录", "severity": "medium", "endpoint": "/api/auth/login"},
                {"type": "rate_limit", "name": "限流缺失-注册接口", "severity": "low", "endpoint": "/api/auth/register"},
                {"type": "sensitive_data", "name": "敏感数据暴露-用户信息", "severity": "medium", "endpoint": "/api/users"},
            ],
        }
    
    @staticmethod
    def mock_s8_filter_false_positives() -> dict:
        return {
            "original_count": 25,
            "filtered_count": 18,
            "removed_count": 7,
            "filter_levels": {
                "L1_rule_based": 3,
                "L2_replay_verified": 2,
                "L3_confidence_scored": 2,
            },
            "remaining_alerts": [
                {"alert": "Cross Site Scripting", "confidence": 0.92},
                {"alert": "SQL Injection", "confidence": 0.95},
                {"alert": "IDOR越权", "confidence": 0.88},
            ],
        }
    
    @staticmethod
    def mock_s8_build_attack_chains() -> dict:
        return {
            "total_chains": 3,
            "chains": [
                {
                    "name": "未授权数据窃取链",
                    "steps": ["ID枚举→IDOR越权→敏感数据暴露"],
                    "feasibility": 0.85,
                    "impact": "high",
                },
                {
                    "name": "XSS→会话劫持链",
                    "steps": ["XSS注入→Cookie窃取→会话劫持"],
                    "feasibility": 0.72,
                    "impact": "high",
                },
                {
                    "name": "限流缺失→暴力破解链",
                    "steps": ["限流缺失→验证码绕过→暴力破解"],
                    "feasibility": 0.65,
                    "impact": "medium",
                },
            ],
        }
    
    # ===== S9 =====
    
    @staticmethod
    def mock_s9_aggregate_results() -> dict:
        return {
            "domains": {
                "functional": {"pass_rate": 0.911, "total": 45, "passed": 41},
                "api": {"pass_rate": 0.933, "total": 120, "passed": 112},
                "performance": {"pass_rate": 0.75, "total": 4, "passed": 3},
                "security": {"high_vulns": 5, "medium_vulns": 10, "low_vulns": 14},
            },
            "overall_pass_rate": 0.922,
        }
    
    @staticmethod
    def mock_s9_evaluate_quality(weights: dict = None) -> dict:
        return {
            "total_score": 78.5,
            "dimensions": {
                "functional": {"score": 91.1, "weight": 0.55},
                "api": {"score": 93.3, "weight": 0.25},
                "performance": {"score": 75.0, "weight": 0.10},
                "security": {"score": 45.0, "weight": 0.10},
            },
            "grade": "B+",
            "trend": "stable",
        }
    
    @staticmethod
    def mock_s9_assess_risk() -> dict:
        return {
            "risk_level": "medium",
            "risk_score": 4.5,
            "risk_matrix": {
                "high_probability_high_impact": 2,
                "high_probability_low_impact": 1,
                "low_probability_high_impact": 3,
                "low_probability_low_impact": 5,
            },
            "top_risks": [
                {"risk": "安全漏洞未修复", "probability": 0.7, "impact": 4, "mitigation": "修复高危漏洞后重新测试"},
                {"risk": "性能峰值不达标", "probability": 0.5, "impact": 3, "mitigation": "优化关键路径或调整SLA"},
            ],
        }
    
    @staticmethod
    def mock_s9_decide_release() -> dict:
        return {
            "decision": "conditional_release",
            "confidence": 0.82,
            "conditions": [
                "修复3个高危安全漏洞",
                "性能峰值场景优化至P95<1s",
            ],
            "risk_tolerance": "moderate",
            "audit_trail": ["R1: 通过", "R2: 通过", "R3: 通过", "R4: 条件通过", "R5: 通过"],
        }
    
    # ===== S10 =====
    
    @staticmethod
    def mock_s10_assemble_report() -> dict:
        return {
            "chapters": 12,
            "total_pages_estimate": 35,
            "data_sources": ["S5", "S6", "S7", "S8", "S9"],
        }
    
    @staticmethod
    def mock_s10_generate_docx() -> dict:
        return {"format": "docx", "path": "./output/test_report.docx", "size_kb": 256}
    
    @staticmethod
    def mock_s10_generate_html() -> dict:
        return {"format": "html", "path": "./output/test_report.html", "size_kb": 180}
    
    @staticmethod
    def mock_s10_generate_dashboard() -> dict:
        return {"format": "html", "path": "./output/dashboard.html", "charts": 4}
    
    @staticmethod
    def mock_s10_save_knowledge() -> dict:
        return {"saved": True, "entries": 12, "path": "./output/knowledge_store.json"}
    
    # ===== Extra =====
    
    @staticmethod
    def mock_ask_user() -> dict:
        return {"status": "auto_resolved", "answer": "继续执行"}
    
    @staticmethod
    def mock_analyze_error() -> dict:
        return {"analysis": "模拟错误分析", "suggestions": ["建议1", "建议2"]}
    
    @staticmethod
    def mock_adjust_strategy() -> dict:
        return {"adjustments": [], "reason": "当前策略无需调整"}
    
    @staticmethod
    def mock_summarize_progress() -> dict:
        return {
            "completed_stages": ["S1", "S2", "S3"],
            "progress_percent": 30.0,
            "steps_completed": 8,
            "errors_count": 0,
        }
    
    # ===== 路由 =====
    
    _MOCK_MAP = None  # 延迟初始化
    
    @classmethod
    def get_mock_data(cls, tool_name: str, **kwargs) -> Optional[dict]:
        """根据工具名获取 mock 数据"""
        if cls._MOCK_MAP is None:
            cls._MOCK_MAP = {
                # S1
                "s1_parse_config": cls.mock_s1_parse_config,
                "s1_extract_requirements": cls.mock_s1_extract_requirements,
                "s1_classify_project": cls.mock_s1_classify_project,
                "s1_configure_weights": cls.mock_s1_configure_weights,
                "s1_analyze_changes": cls.mock_s1_analyze_changes,
                "s1_output_requirement": cls.mock_s1_output_requirement,
                # S2
                "s2_generate_strategy": cls.mock_s2_generate_strategy,
                "s2_trim_scope": cls.mock_s2_trim_scope,
                "s2_rank_priorities": cls.mock_s2_rank_priorities,
                "s2_estimate_resources": cls.mock_s2_estimate_resources,
                # S3
                "s3_parse_openapi": cls.mock_s3_parse_openapi,
                "s3_generate_api_cases": cls.mock_s3_generate_api_cases,
                "s3_generate_ui_cases": cls.mock_s3_generate_ui_cases,
                "s3_generate_perf_cases": cls.mock_s3_generate_perf_cases,
                "s3_generate_security_cases": cls.mock_s3_generate_security_cases,
                "s3_validate_cases": cls.mock_s3_validate_cases,
                # S4
                "s4_check_connectivity": cls.mock_s4_check_connectivity,
                "s4_prebuild_auth": cls.mock_s4_prebuild_auth,
                "s4_check_health": cls.mock_s4_check_health,
                # S5
                "s5_locate_element": cls.mock_s5_locate_element,
                "s5_heal_locator": cls.mock_s5_heal_locator,
                "s5_execute_ui_tests": cls.mock_s5_execute_ui_tests,
                # S6
                "s6_build_request": cls.mock_s6_build_request,
                "s6_execute_api_tests": cls.mock_s6_execute_api_tests,
                "s6_evaluate_assertions": cls.mock_s6_evaluate_assertions,
                "s6_manage_auth": cls.mock_s6_manage_auth,
                # S7
                "s7_generate_jmx": cls.mock_s7_generate_jmx,
                "s7_run_performance": cls.mock_s7_run_performance,
                "s7_analyze_stability": cls.mock_s7_analyze_stability,
                "s7_analyze_bottleneck": cls.mock_s7_analyze_bottleneck,
                # S8
                "s8_run_security_scan": cls.mock_s8_run_security_scan,
                "s8_detect_business_vulns": cls.mock_s8_detect_business_vulns,
                "s8_filter_false_positives": cls.mock_s8_filter_false_positives,
                "s8_build_attack_chains": cls.mock_s8_build_attack_chains,
                # S9
                "s9_aggregate_results": cls.mock_s9_aggregate_results,
                "s9_evaluate_quality": cls.mock_s9_evaluate_quality,
                "s9_assess_risk": cls.mock_s9_assess_risk,
                "s9_decide_release": cls.mock_s9_decide_release,
                # S10
                "s10_assemble_report": cls.mock_s10_assemble_report,
                "s10_generate_docx": cls.mock_s10_generate_docx,
                "s10_generate_html": cls.mock_s10_generate_html,
                "s10_generate_dashboard": cls.mock_s10_generate_dashboard,
                "s10_save_knowledge": cls.mock_s10_save_knowledge,
                # Extra
                "ask_user": cls.mock_ask_user,
                "analyze_error": cls.mock_analyze_error,
                "adjust_strategy": cls.mock_adjust_strategy,
                "summarize_progress": cls.mock_summarize_progress,
            }
        
        factory = cls._MOCK_MAP.get(tool_name)
        if factory is None:
            return None
        
        try:
            return factory(**kwargs)
        except TypeError:
            return factory()
    
    @classmethod
    def has_mock(cls, tool_name: str) -> bool:
        """检查是否有对应的 mock 数据"""
        if cls._MOCK_MAP is None:
            cls._MOCK_MAP = {}  # 触发初始化
            cls._MOCK_MAP = None
            cls.get_mock_data("__test__")
        return tool_name in (cls._MOCK_MAP or {})


class ExceptionSimulator:
    """
    异常场景模拟器
    
    用于测试 Agent 的异常处理能力
    可模拟：超时、连接失败、认证失败、断言失败等
    """
    
    # 预定义的异常场景
    SCENARIOS = {
        "timeout": {
            "tools": ["s5_execute_ui_tests", "s7_run_performance"],
            "error_template": "工具 {tool} 执行超时（{duration}s > {timeout}s）",
            "duration_range": (5, 30),
        },
        "connection_failed": {
            "tools": ["s4_check_connectivity", "s6_execute_api_tests", "s8_run_security_scan"],
            "error_template": "连接失败: {url} - ConnectionRefused",
            "duration_range": (1, 3),
        },
        "auth_failed": {
            "tools": ["s4_prebuild_auth", "s6_execute_api_tests"],
            "error_template": "认证失败: 401 Unauthorized - Token已过期",
            "duration_range": (0, 1),
        },
        "assertion_failed": {
            "tools": ["s6_evaluate_assertions", "s5_execute_ui_tests"],
            "error_template": "断言失败: 期望 {expected}，实际 {actual}",
            "duration_range": (0, 1),
        },
        "resource_exhausted": {
            "tools": ["s7_run_performance"],
            "error_template": "资源不足: 内存使用率 {memory_pct}%，超过阈值",
            "duration_range": (0, 2),
        },
    }
    
    def __init__(self, enabled: bool = False, failure_rate: float = 0.0):
        """
        Args:
            enabled: 是否启用异常模拟
            failure_rate: 失败概率 (0.0-1.0)
        """
        self.enabled = enabled
        self.failure_rate = failure_rate
    
    def should_simulate_failure(self, tool_name: str) -> bool:
        """判断是否应该模拟工具失败"""
        if not self.enabled:
            return False
        if self.failure_rate <= 0:
            return False
        
        # 按概率随机触发
        return random.random() < self.failure_rate
    
    def get_simulated_error(self, tool_name: str) -> Optional[str]:
        """获取模拟的错误信息"""
        for scenario_name, scenario in self.SCENARIOS.items():
            if tool_name in scenario["tools"]:
                template = scenario["error_template"]
                return template.format(
                    tool=tool_name,
                    url="https://api.example.com",
                    duration=random.randint(10, 120),
                    timeout=30,
                    expected="200",
                    actual="500",
                    memory_pct=random.randint(85, 99),
                )
        
        return f"模拟异常: 工具 {tool_name} 执行失败"
