"""
Tool Wrapper 全量验证脚本
========================
验证 S1-S10 + Extra 所有 Tool 的：
1. 实例化是否成功
2. OpenAI Function Calling 格式是否正确
3. 参数校验是否工作
4. 注册中心批量注册
"""

import sys
import os

# 添加项目根目录到 sys.path
project_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if project_root not in sys.path:
    sys.path.insert(0, project_root)


def test_tool_instantiation():
    """测试所有 Tool 的实例化"""
    print("=" * 60)
    print("1. Tool 实例化测试")
    print("=" * 60)
    
    from agent_core.tools import (
        get_s1_tools, get_s2_tools, get_s3_tools, get_s4_tools,
        get_s5_tools, get_s6_tools, get_s7_tools, get_s8_tools,
        get_s9_tools, get_s10_tools, get_extra_tools,
    )
    
    loaders = [
        ("S1-需求分析", get_s1_tools),
        ("S2-测试规划", get_s2_tools),
        ("S3-用例生成", get_s3_tools),
        ("S4-环境准备", get_s4_tools),
        ("S5-UI自动化", get_s5_tools),
        ("S6-接口自动化", get_s6_tools),
        ("S7-性能测试", get_s7_tools),
        ("S8-安全测试", get_s8_tools),
        ("S9-评估决策", get_s9_tools),
        ("S10-报告生成", get_s10_tools),
        ("额外工具", get_extra_tools),
    ]
    
    total_tools = 0
    all_tools = []
    
    for stage_name, loader in loaders:
        try:
            tools = loader()
            count = len(tools)
            total_tools += count
            tool_names = [t.name for t in tools]
            print(f"  ✅ {stage_name}: {count} 个工具 → {tool_names}")
            all_tools.extend(tools)
        except Exception as e:
            print(f"  ❌ {stage_name}: 实例化失败 → {e}")
    
    print(f"\n  总计: {total_tools} 个工具")
    return all_tools


def test_openai_function_format(all_tools):
    """测试 OpenAI Function Calling 格式"""
    print("\n" + "=" * 60)
    print("2. OpenAI Function Calling 格式测试")
    print("=" * 60)
    
    passed = 0
    failed = 0
    
    for tool in all_tools:
        try:
            func_def = tool.to_openai_function()
            
            # 验证结构
            assert func_def["type"] == "function", f"{tool.name}: type 错误"
            assert "function" in func_def, f"{tool.name}: 缺少 function 键"
            assert func_def["function"]["name"] == tool.name, f"{tool.name}: name 不匹配"
            assert func_def["function"]["description"], f"{tool.name}: description 为空"
            assert "properties" in func_def["function"]["parameters"], f"{tool.name}: 缺少 properties"
            
            passed += 1
        except Exception as e:
            print(f"  ❌ {tool.name}: {e}")
            failed += 1
    
    print(f"  ✅ 通过: {passed}, ❌ 失败: {failed}")
    return passed, failed


def test_parameter_validation(all_tools):
    """测试参数校验"""
    print("\n" + "=" * 60)
    print("3. 参数校验测试")
    print("=" * 60)
    
    passed = 0
    failed = 0
    
    for tool in all_tools:
        required = tool.parameters.get("required", [])
        
        if required:
            # 测试缺少必需参数
            err = tool.validate_params()
            if err and "缺少必需参数" in err:
                passed += 1
            else:
                print(f"  ⚠️ {tool.name}: 未检测到缺少必需参数")
                failed += 1
        else:
            # 无必需参数的工具，传空参数应该通过
            err = tool.validate_params()
            if err is None:
                passed += 1
            else:
                print(f"  ⚠️ {tool.name}: 无必需参数但校验失败: {err}")
                failed += 1
    
    print(f"  ✅ 通过: {passed}, ❌ 失败: {failed}")
    return passed, failed


def test_registry():
    """测试注册中心"""
    print("\n" + "=" * 60)
    print("4. 注册中心测试")
    print("=" * 60)
    
    from agent_core.tools import ToolRegistry, register_all_tools
    
    registry = ToolRegistry()
    stats = register_all_tools(registry)
    
    for stage, count in stats.items():
        if isinstance(count, int):
            print(f"  ✅ {stage}: {count} 个工具")
        else:
            print(f"  ❌ {stage}: {count}")
    
    total = stats.get("total", 0)
    print(f"\n  注册中心总计: {len(registry)} 个工具")
    
    # 测试按阶段查询
    for stage in ["1", "2", "3", "4", "5", "6", "7", "8", "9", "10"]:
        tools = registry.get_tools_by_stage(stage)
        print(f"  S{stage} 工具: {[t.name for t in tools]}")
    
    return total


def test_tool_result_format():
    """测试 ToolResult 格式"""
    print("\n" + "=" * 60)
    print("5. ToolResult 格式测试")
    print("=" * 60)
    
    from agent_core.tools.base import ToolResult
    
    # 成功结果
    result_ok = ToolResult(
        success=True,
        data={"key": "value"},
        summary="测试成功",
        artifacts={"file": "/path/to/file"}
    )
    obs_ok = result_ok.to_observation()
    assert "✅" in obs_ok, "成功结果应包含 ✅"
    print(f"  ✅ 成功结果: {obs_ok[:80]}...")
    
    # 失败结果
    result_err = ToolResult(
        success=False,
        error="连接超时"
    )
    obs_err = result_err.to_observation()
    assert "❌" in obs_err, "失败结果应包含 ❌"
    print(f"  ✅ 失败结果: {obs_err}")
    
    # 截断测试
    long_data = {"content": "x" * 5000}
    result_long = ToolResult(success=True, data=long_data, summary="长数据")
    obs_long = result_long.to_observation()
    assert "截断" in obs_long or len(obs_long) < 4000, "长数据应被截断"
    print(f"  ✅ 截断结果: 长度 {len(obs_long)}")
    
    return 3


if __name__ == "__main__":
    import io
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
    print("[TEST] AI 测试系统 Tool Wrapper 全量验证")
    print(f"项目根目录: {project_root}\n")
    
    # 1. 实例化
    all_tools = test_tool_instantiation()
    
    # 2. OpenAI FC 格式
    fc_passed, fc_failed = test_openai_function_format(all_tools)
    
    # 3. 参数校验
    val_passed, val_failed = test_parameter_validation(all_tools)
    
    # 4. 注册中心
    total_registered = test_registry()
    
    # 5. ToolResult 格式
    tr_passed = test_tool_result_format()
    
    # 汇总
    total_passed = fc_passed + val_passed + tr_passed
    total_failed = fc_failed + val_failed
    
    print("\n" + "=" * 60)
    print("[SUMMARY] 验证汇总")
    print("=" * 60)
    print(f"  Tool 总数: {len(all_tools)}")
    print(f"  注册数量: {total_registered}")
    print(f"  FC格式: {fc_passed} 通过 / {fc_failed} 失败")
    print(f"  参数校验: {val_passed} 通过 / {val_failed} 失败")
    print(f"  总通过: {total_passed} / {total_passed + total_failed}")
    
    if total_failed == 0 and total_registered == len(all_tools):
        print("\n[OK] 全部验证通过！")
    else:
        print(f"\n[WARN] 存在 {total_failed} 个失败项")
