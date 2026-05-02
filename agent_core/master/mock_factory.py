"""
Mock 数据工厂函数
=================
从 agent.py 的 _mock_* 方法提取为纯函数。

所有函数均委托 MockDataFactory 生成模拟数据，
供 StageRunner 在 mock_mode 下调用。
"""

from ..tools.mock_data import MockDataFactory


def mock_api_cases():
    """S3 API 用例模拟"""
    data = MockDataFactory.mock_s3_generate_api_cases()
    return data.get("cases_preview", [
        {"id": "API-001", "name": "用户登录", "method": "POST", "path": "/api/auth/login", "priority": "P0"},
        {"id": "API-002", "name": "获取用户列表", "method": "GET", "path": "/api/users", "priority": "P1"},
    ])


def mock_ui_cases():
    """S3 UI 用例模拟"""
    data = MockDataFactory.mock_s3_generate_ui_cases()
    return data.get("cases_preview", [
        {"id": "UI-001", "name": "登录页面", "page": "/login", "priority": "P0"},
    ])


def mock_perf_scenarios():
    """S3 性能场景模拟"""
    data = MockDataFactory.mock_s3_generate_perf_cases()
    return data.get("scenarios", [
        {"id": "PERF-001", "name": "登录接口并发", "endpoint": "/api/auth/login", "concurrency": 100},
    ])


def mock_security_checks():
    """S3 安全检查模拟"""
    data = MockDataFactory.mock_s3_generate_security_cases()
    checks = []
    for cat, count in data.get("categories", {}).items():
        for i in range(count):
            checks.append({
                "id": f"SEC-{cat[:3].upper()}-{i+1:03d}",
                "name": f"{cat}检测项{i+1}",
                "type": cat,
                "priority": "P0" if i == 0 else "P1",
            })
    return checks[:5]


def mock_ui_results():
    """S5 UI 结果模拟"""
    return MockDataFactory.mock_s5_execute_ui_tests()


def mock_api_results():
    """S6 API 结果模拟"""
    return MockDataFactory.mock_s6_execute_api_tests()


def mock_perf_results():
    """S7 性能结果模拟"""
    return MockDataFactory.mock_s7_run_performance()


def mock_stability_results():
    """S7 稳态结果模拟"""
    return MockDataFactory.mock_s7_analyze_stability()


def mock_bottleneck_results():
    """S7 瓶颈结果模拟"""
    return MockDataFactory.mock_s7_analyze_bottleneck()


def mock_zap_results():
    """S8 ZAP 扫描结果模拟"""
    return MockDataFactory.mock_s8_run_security_scan()


def mock_business_vulns():
    """S8 业务漏洞模拟"""
    data = MockDataFactory.mock_s8_detect_business_vulns()
    return data.get("vulnerabilities", [])


def mock_filtered_alerts():
    """S8 过滤告警模拟"""
    data = MockDataFactory.mock_s8_filter_false_positives()
    return data.get("remaining_alerts", [])


def mock_attack_chains():
    """S8 攻击链模拟"""
    data = MockDataFactory.mock_s8_build_attack_chains()
    return data.get("chains", [])
