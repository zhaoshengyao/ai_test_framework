"""
S5 - UI 自动化工具集
====================
将 S5 阶段的 3 个模块封装为 BaseTool 子类

工具列表：
- locate_element: 多策略元素定位（含 Vue3 运行时提取）
- heal_locator: 四层自愈定位
- execute_ui_tests: UI 测试执行引擎
"""

from typing import Any, Optional
import asyncio
import concurrent.futures

from .base import BaseTool, ToolResult


def _import_s5():
    from skills.s5_ui_automation import (
        LocatorEngine, SelfHealingLocator, UIExecutionEngine,
    )
    return LocatorEngine, SelfHealingLocator, UIExecutionEngine


class LocateElementTool(BaseTool):
    """多策略元素定位"""
    
    name = "s5_locate_element"
    description = "基于 Playwright 的多策略元素定位引擎，支持 CSS/XPath/文本/Vue3运行时提取等 12 种定位策略"
    parameters = {
        "type": "object",
        "properties": {
            "primary": {
                "type": "object",
                "description": "主定位器信息，包含 type/value 等字段"
            },
            "fallbacks": {
                "type": "array",
                "description": "备用定位器列表"
            },
            "inject_vue": {
                "type": "boolean",
                "description": "是否注入 Vue3 运行时提取脚本"
            }
        },
        "required": ["primary"]
    }
    
    def execute(self, **kwargs) -> ToolResult:
        try:
            LocatorEngine, *_ = _import_s5()
            engine = LocatorEngine()
            
            # 可选注入 Vue 运行时
            if kwargs.get("inject_vue", False):
                engine.inject_vue_runtime()
            
            primary = kwargs.get("primary", {})
            fallbacks = kwargs.get("fallbacks")
            
            result = engine.locate(primary, fallbacks)
            
            success = result.found if hasattr(result, 'found') else True
            strategy = result.strategy if hasattr(result, 'strategy') else "primary"
            
            return ToolResult(
                success=success,
                data={"strategy_used": strategy, "primary": primary},
                summary=f"元素定位{'成功' if success else '失败'}: 使用 {strategy} 策略"
            )
        except Exception as e:
            return ToolResult(success=False, error=f"元素定位失败: {e}")


class HealLocatorTool(BaseTool):
    """四层自愈定位"""
    
    name = "s5_heal_locator"
    description = "四层递进式自愈策略：属性组合→相对定位→AI推理→人工标记，应对定位器失效"
    parameters = {
        "type": "object",
        "properties": {
            "failed_locator": {
                "type": "object",
                "description": "失效的定位器信息"
            },
            "page_context": {
                "type": "object",
                "description": "页面上下文信息（DOM 结构、相邻元素等）"
            }
        },
        "required": ["failed_locator"]
    }
    
    def execute(self, **kwargs) -> ToolResult:
        try:
            _, SelfHealingLocator, _ = _import_s5()
            healer = SelfHealingLocator()
            
            failed_locator = kwargs.get("failed_locator", {})
            page_context = kwargs.get("page_context")
            
            result = healer.heal(failed_locator, page_context)
            
            healed = result.healed if hasattr(result, 'healed') else False
            level = result.level if hasattr(result, 'level') else "none"
            new_locator = result.new_locator if hasattr(result, 'new_locator') else None
            
            return ToolResult(
                success=healed,
                data={"healed": healed, "heal_level": str(level),
                      "new_locator": str(new_locator) if new_locator else None},
                summary=f"自愈{'成功' if healed else '失败'}: 层级 {level}"
            )
        except Exception as e:
            return ToolResult(success=False, error=f"自愈定位失败: {e}")


class ExecuteUITestsTool(BaseTool):
    """UI 测试执行引擎"""
    
    name = "s5_execute_ui_tests"
    description = "基于 Playwright 的 UI 测试执行引擎，集成四层自愈机制，执行 UI 测试用例并收集结果"
    parameters = {
        "type": "object",
        "properties": {
            "ui_cases": {
                "type": "array",
                "description": "UI 测试用例列表"
            },
            "base_url": {
                "type": "string",
                "description": "目标系统基础 URL"
            },
            "browser": {
                "type": "string",
                "description": "浏览器类型: chromium/firefox/webkit",
                "enum": ["chromium", "firefox", "webkit"]
            },
            "headless": {
                "type": "boolean",
                "description": "是否无头模式运行，默认 true"
            }
        },
        "required": ["ui_cases", "base_url"]
    }
    
    # 默认超时（秒）
    DEFAULT_TIMEOUT_SEC: int = 120
    
    def execute(self, **kwargs) -> ToolResult:
        try:
            _, _, UIExecutionEngine = _import_s5()
            
            # 截图目录：优先使用本次执行目录下的 screenshots/
            from shared import get_run_dir
            _run = get_run_dir()
            screenshot_dir = str(_run / "screenshots") if _run else "screenshots"
            
            engine = UIExecutionEngine(screenshot_dir=screenshot_dir)
            
            browser = kwargs.get("browser", "chromium")
            headless = kwargs.get("headless", True)
            
            # setup_browser 和 execute_case 是 async 协程，需要在新线程中运行 asyncio.run()
            ui_cases = kwargs.get("ui_cases", [])
            
            # 格式守卫：ui_cases 必须是列表
            if not isinstance(ui_cases, list):
                return ToolResult(
                    success=False,
                    error=f"ui_cases 必须是列表，收到 {type(ui_cases).__name__}（值: {str(ui_cases)[:80]}）。"
                          "请传入 [{\"case_id\": \"...\", \"steps\": [...]}] 格式的用例列表。"
                )
            if not ui_cases:
                return ToolResult(
                    success=False,
                    error="ui_cases 为空列表，请先通过 s3_generate_ui_cases 生成 UI 测试用例再调用此工具。"
                )
            
            async def _run_all():
                await engine.setup_browser({"browser_type": browser, "headless": headless})
                try:
                    results = []
                    for i, case in enumerate(ui_cases):
                        case_id = case.get("id", f"ui_case_{i+1}") if isinstance(case, dict) else f"ui_case_{i+1}"
                        result = await engine.execute_case(case, case_id=case_id)
                        results.append(result)
                    return results
                finally:
                    await engine.teardown_browser()
            
            # 在新线程中运行 asyncio.run()，避免与已有事件循环冲突
            with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
                future = pool.submit(asyncio.run, _run_all())
                try:
                    results = future.result(timeout=self.DEFAULT_TIMEOUT_SEC)
                except concurrent.futures.TimeoutError:
                    future.cancel()
                    return ToolResult(success=False, error=f"UI 测试执行超时（{self.DEFAULT_TIMEOUT_SEC}s）")
            
            total = len(results)
            passed = sum(1 for r in results if hasattr(r, 'status') and r.status.value == 'PASSED')
            failed = total - passed
            healed = sum(1 for r in results if hasattr(r, 'healed_steps') and r.healed_steps > 0)
            
            return ToolResult(
                success=True,
                data={"total": total, "passed": passed, "failed": failed,
                      "healed": healed},
                summary=f"UI 测试执行完成: {passed}/{total} 通过, {healed} 次自愈"
            )
        except asyncio.TimeoutError:
            return ToolResult(success=False, error=f"UI 测试执行超时（{self.DEFAULT_TIMEOUT_SEC}s）")
        except concurrent.futures.TimeoutError:
            return ToolResult(success=False, error=f"UI 测试执行超时（{self.DEFAULT_TIMEOUT_SEC}s）")
        except Exception as e:
            return ToolResult(success=False, error=f"UI 测试执行失败: {e}")


def get_s5_tools() -> list[BaseTool]:
    """获取 S5 阶段所有工具实例"""
    return [
        LocateElementTool(),
        HealLocatorTool(),
        ExecuteUITestsTool(),
    ]
