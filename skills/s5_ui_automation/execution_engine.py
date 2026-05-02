"""
S5.3 - UI执行引擎
==================
基于 Playwright 的 UI 测试执行引擎，集成四层自愈。

支持：
- 浏览器生命周期管理（启动/关闭/重启）
- 多种 UI 操作执行（点击/输入/选择/等待/验证/截图）
- 四层自愈自动触发
- 执行结果收集和截图保存

专利点：
- 自愈驱动的 UI 执行引擎（定位失败自动触发自愈，用例不中断）
- Vue3 动态渲染元素定位与自愈（识别 Vue 虚拟 DOM 变更）
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Optional

from playwright.async_api import (
    async_playwright,
    Browser,
    BrowserContext,
    Page,
    Playwright,
)

from .locator_engine import LocatorEngine, LocatorCandidate, LocatorResult, LocatorType
from .self_healing_locator import SelfHealingLocator, ElementStatus, SelfHealResult

logger = logging.getLogger(__name__)


# ─── 数据模型 ───────────────────────────────────────────────

class ExecutionStatus(str, Enum):
    PASSED = "PASSED"
    FAILED = "FAILED"
    PASS_WITH_HEAL = "PASS_WITH_HEAL"
    SKIPPED = "SKIPPED"
    ERROR = "ERROR"


class ActionType(str, Enum):
    """UI 操作类型"""
    NAVIGATE = "navigate"
    CLICK = "click"
    FILL = "fill"
    SELECT = "select"
    CHECK = "check"
    UNCHECK = "unchecked"
    HOVER = "hover"
    PRESS = "press"
    WAIT = "wait"
    ASSERT_VISIBLE = "assert_visible"
    ASSERT_TEXT = "assert_text"
    ASSERT_URL = "assert_url"
    ASSERT_VALUE = "assert_value"
    SCREENSHOT = "screenshot"
    SCROLL = "scroll"
    UPLOAD = "upload"
    DOWNLOAD = "download"
    DIALOG_ACCEPT = "dialog_accept"
    DIALOG_DISMISS = "dialog_dismiss"
    WAIT_FOR_NAVIGATION = "wait_for_navigation"
    RELOAD = "reload"
    EVALUATE = "evaluate"  # 执行 JS


@dataclass
class UIStep:
    """UI 测试步骤"""
    action: ActionType
    # 定位信息
    locator: dict[str, Any] = field(default_factory=dict)
    fallback_locators: list[dict[str, Any]] = field(default_factory=list)
    # 操作参数
    value: str = ""
    # 上下文描述（用于自愈和日志）
    description: str = ""
    # 等待时间（毫秒）
    timeout: int = 10000
    # 额外参数
    options: dict[str, Any] = field(default_factory=dict)


@dataclass
class StepResult:
    """单步执行结果"""
    step_index: int
    action_type: str
    status: ExecutionStatus = ExecutionStatus.PASSED
    duration_ms: float = 0
    screenshot_path: str = ""
    error_message: str = ""
    heal_applied: bool = False
    heal_details: str = ""
    # 实际使用的定位器
    used_locator: Optional[LocatorCandidate] = None


@dataclass
class UIExecutionResult:
    """UI用例执行结果"""
    case_id: str
    status: ExecutionStatus = ExecutionStatus.PASSED
    total_steps: int = 0
    passed_steps: int = 0
    failed_steps: int = 0
    healed_steps: int = 0
    skipped_steps: int = 0
    duration_ms: float = 0
    step_results: list[StepResult] = field(default_factory=list)
    screenshots: list[str] = field(default_factory=list)
    error_summary: str = ""
    # 浏览器信息
    browser_type: str = "chromium"
    viewport: dict[str, int] = field(default_factory=lambda: {"width": 1280, "height": 720})


# ─── 执行引擎 ───────────────────────────────────────────────

class UIExecutionEngine:
    """
    S5.3 UI执行引擎
    基于 Playwright 驱动，集成四层自愈的 UI 测试执行引擎
    """

    def __init__(
        self,
        screenshot_dir: str | Path | None = None,
        headless: bool = True,
        browser_type: str = "chromium",
        viewport: dict[str, int] | None = None,
        slow_mo: int = 0,
    ) -> None:
        self._playwright: Optional[Playwright] = None
        self._browser: Optional[Browser] = None
        self._context: Optional[BrowserContext] = None
        self._page: Optional[Page] = None

        self.locator_engine = LocatorEngine()
        self.healing_locator = SelfHealingLocator(self.locator_engine)

        self._headless = headless
        self._browser_type = browser_type
        self._viewport = viewport or {"width": 1280, "height": 720}
        self._slow_mo = slow_mo
        self._screenshot_dir = Path(screenshot_dir) if screenshot_dir else Path("screenshots")
        self._screenshot_counter = 0

    # ── 浏览器生命周期 ──

    async def setup_browser(self, config: dict[str, Any] | None = None) -> None:
        """
        初始化 Playwright 浏览器

        Args:
            config: 浏览器配置，支持：
                - headless: bool
                - browser_type: "chromium" | "firefox" | "webkit"
                - viewport: {"width": int, "height": int}
                - slow_mo: int (毫秒)
                - base_url: str
                - storage_state: str (session 文件路径)
        """
        if config:
            self._headless = config.get("headless", self._headless)
            self._browser_type = config.get("browser_type", self._browser_type)
            self._viewport = config.get("viewport", self._viewport)
            self._slow_mo = config.get("slow_mo", self._slow_mo)

        self._playwright = await async_playwright().start()

        # 选择浏览器类型
        if self._browser_type == "firefox":
            browser_launcher = self._playwright.firefox
        elif self._browser_type == "webkit":
            browser_launcher = self._playwright.webkit
        else:
            browser_launcher = self._playwright.chromium

        self._browser = await browser_launcher.launch(
            headless=self._headless,
            slow_mo=self._slow_mo,
        )

        # 创建上下文
        context_options: dict[str, Any] = {
            "viewport": self._viewport,
            "ignore_https_errors": True,
        }

        # Session 恢复
        storage_state = (config or {}).get("storage_state")
        if storage_state:
            context_options["storage_state"] = storage_state

        self._context = await self._browser.new_context(**context_options)

        # 创建页面
        self._page = await self._context.new_page()
        self.locator_engine.set_page(self._page)

        # 设置默认超时
        self._page.set_default_timeout(10000)
        self._page.set_default_navigation_timeout(30000)

        # 确保截图目录存在
        self._screenshot_dir.mkdir(parents=True, exist_ok=True)

        logger.info(
            f"Browser started: {self._browser_type}, "
            f"headless={self._headless}, "
            f"viewport={self._viewport}"
        )

    async def teardown_browser(self) -> None:
        """关闭浏览器"""
        try:
            if self._context:
                await self._context.close()
            if self._browser:
                await self._browser.close()
            if self._playwright:
                await self._playwright.stop()
        except Exception as e:
            logger.warning(f"Browser teardown error: {e}")
        finally:
            self._page = None
            self._context = None
            self._browser = None
            self._playwright = None

    @property
    def page(self) -> Page | None:
        """获取当前 Page 对象"""
        return self._page

    async def new_page(self) -> Page:
        """创建新页面"""
        if not self._context:
            raise RuntimeError("Browser context not initialized")
        self._page = await self._context.new_page()
        self.locator_engine.set_page(self._page)
        return self._page

    # ── 用例执行 ──

    async def execute_case(
        self,
        case: dict[str, Any] | list[UIStep],
        case_id: str = "",
    ) -> UIExecutionResult:
        """
        执行单个 UI 测试用例

        Args:
            case: UI 测试用例，支持两种格式：
                - dict: {"case_id": "...", "steps": [...]}
                - list[UIStep]: 步骤列表
            case_id: 用例 ID（list 格式时使用）

        Returns:
            UIExecutionResult 执行结果
        """
        start = time.time()

        # 解析用例格式（容错：LLM 可能传入 int/str/None）
        if isinstance(case, list):
            steps = case
            cid = case_id or "unknown"
        elif isinstance(case, dict):
            steps = case.get("steps", [])
            # steps 本身也可能是非列表（int/str）
            if not isinstance(steps, list):
                steps = []
            cid = case.get("case_id", case_id or "unknown")
        else:
            # int / str / None → 空用例，直接跳过
            steps = []
            cid = case_id or f"invalid_case_{type(case).__name__}"

        result = UIExecutionResult(
            case_id=cid,
            total_steps=len(steps),
            browser_type=self._browser_type,
            viewport=self._viewport.copy(),
        )

        # 逐步执行
        for i, step_def in enumerate(steps):
            # 统一转成 UIStep
            step = self._normalize_step(step_def)

            step_result = await self._execute_step(i, step)
            result.step_results.append(step_result)

            if step_result.status == ExecutionStatus.PASSED:
                result.passed_steps += 1
            elif step_result.status == ExecutionStatus.PASS_WITH_HEAL:
                result.passed_steps += 1
                result.healed_steps += 1
            elif step_result.status == ExecutionStatus.SKIPPED:
                result.skipped_steps += 1
            else:
                result.failed_steps += 1

            # 失败时截图
            if step_result.status == ExecutionStatus.FAILED:
                screenshot_path = await self._take_screenshot(f"{cid}_step{i}_failed")
                if screenshot_path:
                    step_result.screenshot_path = screenshot_path
                    result.screenshots.append(screenshot_path)

        # 汇总状态
        if result.failed_steps > 0:
            result.status = ExecutionStatus.FAILED
        elif result.healed_steps > 0:
            result.status = ExecutionStatus.PASS_WITH_HEAL
        elif result.skipped_steps == result.total_steps:
            result.status = ExecutionStatus.SKIPPED
        else:
            result.status = ExecutionStatus.PASSED

        result.duration_ms = round((time.time() - start) * 1000, 1)
        return result

    # ── 步骤执行 ──

    async def _execute_step(self, index: int, step: UIStep) -> StepResult:
        """执行单个步骤"""
        step_start = time.time()
        result = StepResult(
            step_index=index,
            action_type=step.action.value,
        )

        # 占位 SKIP 步骤（由 _normalize_step 生成，表示格式非法的步骤）
        if step.options.get("_skip"):
            result.status = ExecutionStatus.SKIPPED
            result.error_message = step.description
            result.duration_ms = 0
            return result

        try:
            action = step.action

            # 不需要定位器的操作
            if action == ActionType.NAVIGATE:
                await self._page.goto(step.value, timeout=step.timeout)
                result.status = ExecutionStatus.PASSED

            elif action == ActionType.WAIT:
                ms = int(step.value) if step.value else 1000
                await asyncio.sleep(ms / 1000)
                result.status = ExecutionStatus.PASSED

            elif action == ActionType.WAIT_FOR_NAVIGATION:
                await self._page.wait_for_load_state("networkidle", timeout=step.timeout)
                result.status = ExecutionStatus.PASSED

            elif action == ActionType.RELOAD:
                await self._page.reload(timeout=step.timeout)
                result.status = ExecutionStatus.PASSED

            elif action == ActionType.SCREENSHOT:
                path = await self._take_screenshot(step.value or f"step{index}")
                result.screenshot_path = path
                result.status = ExecutionStatus.PASSED

            elif action == ActionType.EVALUATE:
                await self._page.evaluate(step.value)
                result.status = ExecutionStatus.PASSED

            elif action == ActionType.ASSERT_URL:
                current_url = self._page.url
                if step.value in current_url:
                    result.status = ExecutionStatus.PASSED
                else:
                    result.status = ExecutionStatus.FAILED
                    result.error_message = f"URL assertion failed: '{step.value}' not in '{current_url}'"

            elif action == ActionType.DIALOG_ACCEPT:
                self._page.on("dialog", lambda dialog: dialog.accept())
                result.status = ExecutionStatus.PASSED

            elif action == ActionType.DIALOG_DISMISS:
                self._page.on("dialog", lambda dialog: dialog.dismiss())
                result.status = ExecutionStatus.PASSED

            # 需要定位器的操作
            elif action in (
                ActionType.CLICK, ActionType.FILL, ActionType.SELECT,
                ActionType.CHECK, ActionType.UNCHECK, ActionType.HOVER,
                ActionType.PRESS, ActionType.ASSERT_VISIBLE, ActionType.ASSERT_TEXT,
                ActionType.ASSERT_VALUE, ActionType.SCROLL, ActionType.UPLOAD,
            ):
                result = await self._execute_located_action(step, result)

            else:
                result.status = ExecutionStatus.SKIPPED
                result.error_message = f"Unknown action type: {action.value}"

        except Exception as e:
            result.status = ExecutionStatus.FAILED
            result.error_message = str(e)[:500]
            logger.error(f"Step {index} execution error: {e}")

        result.duration_ms = round((time.time() - step_start) * 1000, 1)
        return result

    async def _execute_located_action(self, step: UIStep, result: StepResult) -> StepResult:
        """执行需要定位器的操作（含自愈）"""
        # 1. 尝试定位
        locate_result = await self.locator_engine.locate(
            primary=step.locator,
            fallbacks=step.fallback_locators,
        )

        pw_locator = None
        heal_applied = False
        heal_details = ""

        if locate_result.success and locate_result.used_locator:
            # 定位成功，获取 Playwright Locator
            pw_locator = self.locator_engine._to_playwright_locator(locate_result.used_locator)
            result.used_locator = locate_result.used_locator
        else:
            # 2. 定位失败 → 触发自愈
            if step.locator:
                failed_candidate = LocatorEngine._build_candidate(step.locator, "primary")
                # 构建元素上下文（从 locator 和 description 推导）
                element_context = self._build_element_context(step)

                heal_result = await self.healing_locator.heal(failed_candidate, element_context)

                if heal_result.heal_applied and heal_result.healed_locator:
                    pw_locator = self.locator_engine._to_playwright_locator(heal_result.healed_locator)
                    result.used_locator = heal_result.healed_locator
                    heal_applied = True
                    heal_details = f"L{heal_result.heal_level.value}: {heal_result.healed_locator.to_dict()}"
                else:
                    result.status = ExecutionStatus.FAILED
                    result.error_message = f"定位失败且自愈未成功: {step.description or step.locator}"
                    result.heal_applied = False
                    return result

        if not pw_locator:
            result.status = ExecutionStatus.FAILED
            result.error_message = f"无法创建 Playwright 定位器: {step.locator}"
            return result

        # 3. 执行操作
        try:
            action = step.action
            timeout = step.timeout

            if action == ActionType.CLICK:
                await pw_locator.click(timeout=timeout)
                result.status = ExecutionStatus.PASSED

            elif action == ActionType.FILL:
                await pw_locator.fill(step.value, timeout=timeout)
                result.status = ExecutionStatus.PASSED

            elif action == ActionType.SELECT:
                await pw_locator.select_option(step.value, timeout=timeout)
                result.status = ExecutionStatus.PASSED

            elif action == ActionType.CHECK:
                await pw_locator.check(timeout=timeout)
                result.status = ExecutionStatus.PASSED

            elif action == ActionType.UNCHECK:
                await pw_locator.uncheck(timeout=timeout)
                result.status = ExecutionStatus.PASSED

            elif action == ActionType.HOVER:
                await pw_locator.hover(timeout=timeout)
                result.status = ExecutionStatus.PASSED

            elif action == ActionType.PRESS:
                await pw_locator.press(step.value, timeout=timeout)
                result.status = ExecutionStatus.PASSED

            elif action == ActionType.ASSERT_VISIBLE:
                is_visible = await pw_locator.is_visible()
                if is_visible:
                    result.status = ExecutionStatus.PASSED
                else:
                    result.status = ExecutionStatus.FAILED
                    result.error_message = f"元素不可见: {step.description}"

            elif action == ActionType.ASSERT_TEXT:
                actual_text = await pw_locator.text_content(timeout=timeout)
                expected = step.value
                if actual_text and expected in actual_text:
                    result.status = ExecutionStatus.PASSED
                else:
                    result.status = ExecutionStatus.FAILED
                    result.error_message = f"文本断言失败: 期望包含'{expected}', 实际'{actual_text}'"

            elif action == ActionType.ASSERT_VALUE:
                actual_value = await pw_locator.input_value(timeout=timeout)
                expected = step.value
                if actual_value == expected:
                    result.status = ExecutionStatus.PASSED
                else:
                    result.status = ExecutionStatus.FAILED
                    result.error_message = f"值断言失败: 期望'{expected}', 实际'{actual_value}'"

            elif action == ActionType.SCROLL:
                await pw_locator.scroll_into_view_if_needed(timeout=timeout)
                result.status = ExecutionStatus.PASSED

            elif action == ActionType.UPLOAD:
                await pw_locator.set_input_files(step.value, timeout=timeout)
                result.status = ExecutionStatus.PASSED

            # 自愈标记
            if heal_applied:
                result.heal_applied = True
                result.heal_details = heal_details
                result.status = ExecutionStatus.PASS_WITH_HEAL

        except Exception as e:
            result.status = ExecutionStatus.FAILED
            result.error_message = str(e)[:500]

        return result

    # ── 辅助方法 ──

    @staticmethod
    def _normalize_step(step_def: Any) -> UIStep:
        """统一步骤格式，对非法类型降级为 SKIP 而非抛异常"""
        if isinstance(step_def, UIStep):
            return step_def

        if isinstance(step_def, dict):
            action_str = step_def.get("action", "click")
            try:
                action = ActionType(action_str)
            except ValueError:
                action = ActionType.CLICK

            return UIStep(
                action=action,
                locator=step_def.get("locator", {}),
                fallback_locators=step_def.get("fallback_locators", []),
                value=step_def.get("value", ""),
                description=step_def.get("description", ""),
                timeout=step_def.get("timeout", 10000),
                options=step_def.get("options", {}),
            )

        if isinstance(step_def, str):
            # LLM 有时把步骤描述作为字符串传入，尝试解析为 navigate 或 click
            return UIStep(
                action=ActionType.NAVIGATE if step_def.startswith("http") else ActionType.CLICK,
                locator={"type": "text", "value": step_def},
                description=step_def,
            )

        # int / None / 其他不可识别类型 → 生成一个占位 SKIP 步骤，不抛异常
        return UIStep(
            action=ActionType.CLICK,
            locator={},
            description=f"[SKIP: invalid step type {type(step_def).__name__}]",
            options={"_skip": True},
        )

    @staticmethod
    def _build_element_context(step: UIStep) -> dict[str, Any]:
        """从步骤信息构建元素上下文（用于自愈）"""
        context: dict[str, Any] = {}

        # 从 locator 提取信息
        loc = step.locator
        if loc.get("type") == "text":
            context["textContent"] = loc.get("value", "")
        elif loc.get("type") == "role":
            context["role"] = loc.get("value", "")
        elif loc.get("type") == "aria-label":
            context["ariaLabel"] = loc.get("value", "")
        elif loc.get("type") == "data-testid":
            context["dataTestId"] = loc.get("value", "")
        elif loc.get("type") == "css":
            context["cssSelector"] = loc.get("value", "")
        elif loc.get("type") == "placeholder":
            context["placeholder"] = loc.get("value", "")

        # 从描述补充
        if step.description:
            context["description"] = step.description

        # 从 action 类型推断
        if step.action == ActionType.CLICK:
            context["tag"] = "button"
            context["role"] = context.get("role", "button")
        elif step.action == ActionType.FILL:
            context["tag"] = "input"
        elif step.action == ActionType.SELECT:
            context["tag"] = "select"

        return context

    async def _take_screenshot(self, name: str) -> str:
        """截图并保存"""
        if not self._page:
            return ""

        try:
            self._screenshot_counter += 1
            filename = f"{name}_{self._screenshot_counter}.png"
            filepath = self._screenshot_dir / filename
            await self._page.screenshot(path=str(filepath), full_page=False)
            return str(filepath)
        except Exception as e:
            logger.warning(f"Screenshot failed: {e}")
            return ""

    # ── 便捷方法 ──

    async def goto(self, url: str) -> None:
        """导航到 URL"""
        if self._page:
            await self._page.goto(url)

    async def click(self, locator: dict[str, Any], **kwargs: Any) -> StepResult:
        """快捷点击"""
        step = UIStep(action=ActionType.CLICK, locator=locator, **kwargs)
        return await self._execute_step(0, step)

    async def fill(self, locator: dict[str, Any], value: str, **kwargs: Any) -> StepResult:
        """快捷输入"""
        step = UIStep(action=ActionType.FILL, locator=locator, value=value, **kwargs)
        return await self._execute_step(0, step)

    async def assert_visible(self, locator: dict[str, Any], **kwargs: Any) -> StepResult:
        """快捷可见性断言"""
        step = UIStep(action=ActionType.ASSERT_VISIBLE, locator=locator, **kwargs)
        return await self._execute_step(0, step)

    async def assert_text(self, locator: dict[str, Any], expected: str, **kwargs: Any) -> StepResult:
        """快捷文本断言"""
        step = UIStep(action=ActionType.ASSERT_TEXT, locator=locator, value=expected, **kwargs)
        return await self._execute_step(0, step)

    async def assert_url(self, expected: str, **kwargs: Any) -> StepResult:
        """快捷 URL 断言"""
        step = UIStep(action=ActionType.ASSERT_URL, value=expected, **kwargs)
        return await self._execute_step(0, step)

    async def save_session(self, path: str) -> None:
        """保存当前浏览器 session（含 cookies/localStorage）"""
        if self._context:
            await self._context.storage_state(path=path)

    async def get_heal_stats(self) -> dict[str, Any]:
        """获取自愈统计"""
        return self.healing_locator.get_heal_statistics()
