"""
S5.1 - 定位器引擎
==================
基于 Playwright 的多策略元素定位引擎，支持 Vue3 运行时提取。

专利点：
- Vue3 运行时提取定位（通过 __vue_app__ 注入脚本获取组件信息）
- 多策略定位器候选排序（置信度加权选择最优定位器）
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Optional, TYPE_CHECKING

if TYPE_CHECKING:
    from playwright.async_api import Page, Locator as PwLocator

logger = logging.getLogger(__name__)


class LocatorType(str, Enum):
    """定位器类型"""
    CSS = "css"
    XPATH = "xpath"
    DATA_TESTID = "data-testid"
    TEXT = "text"
    ROLE = "role"
    ARIA_LABEL = "aria-label"
    PLACEHOLDER = "placeholder"
    LABEL = "label"
    ALT_TEXT = "alt-text"
    TITLE = "title"
    TEST_ID = "test-id"
    VUE_RUNTIME = "vue-runtime"
    RELATIVE = "relative"


@dataclass
class LocatorCandidate:
    """定位器候选"""
    locator_type: LocatorType
    value: str
    confidence: float = 1.0       # 置信度 0.0~1.0
    source: str = "primary"       # primary / fallback / healed

    def to_dict(self) -> dict[str, Any]:
        return {
            "type": self.locator_type.value,
            "value": self.value,
            "confidence": self.confidence,
            "source": self.source,
        }


@dataclass
class LocatorResult:
    """定位结果"""
    success: bool = False
    element_found: bool = False
    used_locator: Optional[LocatorCandidate] = None
    tried_locators: list[LocatorCandidate] = field(default_factory=list)
    heal_applied: bool = False
    execution_time_ms: float = 0
    element_count: int = 0        # 匹配到的元素数量
    vue_info: dict[str, Any] = field(default_factory=dict)  # Vue 运行时信息


# Vue3 运行时提取脚本
VUE3_EXTRACT_SCRIPT = """
() => {
    const results = [];
    // 查找所有 Vue3 挂载点
    const allElements = document.querySelectorAll('*');
    for (const el of allElements) {
        // Vue 3 挂载在 __vue_app__
        const vueApp = el.__vue_app__;
        if (vueApp) {
            const rootComponent = vueApp._instance;
            results.push({
                selector: el.tagName.toLowerCase() + (el.id ? '#' + el.id : '') + (el.className ? '.' + el.className.split(' ').join('.') : ''),
                isRoot: true,
                componentName: rootComponent?.type?.name || rootComponent?.type?.__name || 'Anonymous',
                props: Object.keys(rootComponent?.setupState || {}),
            });
            break;  // 只取根实例
        }

        // Vue 3 组件实例挂在 __vueParentComponent
        const vueInstance = el.__vueParentComponent;
        if (vueInstance) {
            const name = vueInstance.type?.name || vueInstance.type?.__name || vueInstance.type?.__file?.split('/').pop()?.replace('.vue', '') || 'Anonymous';
            const props = {};
            if (vueInstance.setupState) {
                for (const key of Object.keys(vueInstance.setupState)) {
                    const val = vueInstance.setupState[key];
                    if (typeof val !== 'function' && typeof val !== 'object') {
                        props[key] = val;
                    }
                }
            }
            results.push({
                selector: el.tagName.toLowerCase() + (el.id ? '#' + el.id : '') + (el.className ? '.' + el.className.split(' ').join('.') : ''),
                isRoot: false,
                componentName: name,
                props: props,
            });
        }
    }
    return results;
}
"""


class LocatorEngine:
    """
    S5.1 定位器引擎
    基于 Playwright 的多策略元素定位，支持 Vue3 运行时提取
    """

    def __init__(self, page: Optional[Page] = None) -> None:
        self._page: Optional[Page] = page
        self._runtime_injected = False
        self._vue_components: list[dict[str, Any]] = []

    def set_page(self, page: Page) -> None:
        """设置 Playwright Page 对象"""
        self._page = page
        self._runtime_injected = False

    async def locate(
        self,
        primary: dict[str, Any],
        fallbacks: list[dict[str, Any]] | None = None,
    ) -> LocatorResult:
        """
        定位元素

        策略顺序：
        1. 主定位器尝试
        2. 备选定位器依次尝试
        3. 返回结果（自愈由 SelfHealingLocator 在外层处理）

        Args:
            primary: 主定位器 {"type": "css", "value": ".btn-primary"}
            fallbacks: 备选定位器列表

        Returns:
            LocatorResult 定位结果
        """
        import time
        start = time.time()

        result = LocatorResult()

        # 尝试主定位器
        candidate = self._build_candidate(primary, "primary")
        result.tried_locators.append(candidate)

        found, count = await self._try_locate(candidate)
        if found:
            result.success = True
            result.element_found = True
            result.used_locator = candidate
            result.element_count = count
            result.execution_time_ms = round((time.time() - start) * 1000, 1)
            return result

        # 尝试备选定位器
        for fb in (fallbacks or []):
            candidate = self._build_candidate(fb, "fallback")
            result.tried_locators.append(candidate)
            found, count = await self._try_locate(candidate)
            if found:
                result.success = True
                result.element_found = True
                result.used_locator = candidate
                result.element_count = count
                result.execution_time_ms = round((time.time() - start) * 1000, 1)
                return result

        result.execution_time_ms = round((time.time() - start) * 1000, 1)
        return result

    async def inject_vue_runtime(self) -> bool:
        """
        注入 Vue3 运行时提取脚本，提取页面中的 Vue 组件信息

        Returns:
            是否成功提取到 Vue 组件
        """
        if not self._page:
            logger.warning("Page not set, cannot inject Vue runtime")
            return False

        try:
            self._vue_components = await self._page.evaluate(VUE3_EXTRACT_SCRIPT)
            self._runtime_injected = True
            logger.info(f"Vue runtime injected, found {len(self._vue_components)} components")
            return bool(self._vue_components)
        except Exception as e:
            logger.warning(f"Vue runtime injection failed: {e}")
            self._runtime_injected = False
            return False

    async def extract_vue_components(self) -> list[dict[str, Any]]:
        """
        从页面提取 Vue3 组件信息

        Returns:
            组件信息列表 [{"name": "...", "props": {...}, "selector": "..."}]
        """
        if not self._runtime_injected:
            await self.inject_vue_runtime()
        return self._vue_components

    async def locate_by_vue_component(self, component_name: str) -> LocatorResult:
        """
        通过 Vue 组件名定位元素

        Args:
            component_name: Vue 组件名

        Returns:
            LocatorResult
        """
        result = LocatorResult()

        if not self._runtime_injected:
            await self.inject_vue_runtime()

        # 在提取的组件中查找
        for comp in self._vue_components:
            if comp.get("componentName") == component_name:
                selector = comp.get("selector", "")
                if selector:
                    candidate = LocatorCandidate(
                        locator_type=LocatorType.VUE_RUNTIME,
                        value=selector,
                        confidence=0.85,
                        source="vue-runtime",
                    )
                    found, count = await self._try_locate(candidate)
                    if found:
                        result.success = True
                        result.element_found = True
                        result.used_locator = candidate
                        result.element_count = count
                        result.vue_info = comp
                        return result

        return result

    # ── Playwright 定位器映射 ──

    def _to_playwright_locator(self, candidate: LocatorCandidate) -> Optional[PwLocator]:
        """将 LocatorCandidate 转换为 Playwright Locator"""
        if not self._page:
            return None

        lt = candidate.locator_type
        val = candidate.value

        try:
            if lt == LocatorType.CSS:
                return self._page.locator(val)
            elif lt == LocatorType.XPATH:
                return self._page.locator(f"xpath={val}")
            elif lt == LocatorType.DATA_TESTID:
                return self._page.get_by_test_id(val)
            elif lt == LocatorType.TEXT:
                return self._page.get_by_text(val)
            elif lt == LocatorType.ROLE:
                # value 格式: "button" 或 "button[name=Submit]"
                role, name = self._parse_role_value(val)
                if name:
                    return self._page.get_by_role(role, name=name)
                return self._page.get_by_role(role)
            elif lt == LocatorType.ARIA_LABEL:
                return self._page.get_by_label(val)
            elif lt == LocatorType.PLACEHOLDER:
                return self._page.get_by_placeholder(val)
            elif lt == LocatorType.LABEL:
                return self._page.get_by_label(val)
            elif lt == LocatorType.ALT_TEXT:
                return self._page.get_by_alt_text(val)
            elif lt == LocatorType.TITLE:
                return self._page.get_by_title(val)
            elif lt == LocatorType.TEST_ID:
                return self._page.get_by_test_id(val)
            elif lt == LocatorType.VUE_RUNTIME:
                # Vue 提取到的 selector 用 CSS 定位
                return self._page.locator(val)
            elif lt == LocatorType.XPATH:
                return self._page.locator(f"xpath={val}")
            else:
                # 默认用 CSS
                return self._page.locator(val)
        except Exception as e:
            logger.debug(f"Failed to create Playwright locator for {candidate}: {e}")
            return None

    @staticmethod
    def _parse_role_value(value: str) -> tuple[str, str]:
        """解析 role 定位值，如 'button[name=Submit]' → ('button', 'Submit')"""
        if "[" in value and "]" in value:
            role = value[:value.index("[")]
            attr = value[value.index("[") + 1:value.index("]")]
            if attr.startswith("name="):
                return role, attr[5:]
        return value, ""

    async def _try_locate(self, candidate: LocatorCandidate) -> tuple[bool, int]:
        """
        尝试用 Playwright 定位元素

        Returns:
            (是否找到, 匹配数量)
        """
        locator = self._to_playwright_locator(candidate)
        if locator is None:
            return False, 0

        try:
            count = await locator.count()
            return count > 0, count
        except Exception as e:
            logger.debug(f"Locate attempt failed for {candidate}: {e}")
            return False, 0

    @staticmethod
    def _build_candidate(locator_dict: dict[str, Any], source: str) -> LocatorCandidate:
        """构建定位器候选"""
        loc_type = locator_dict.get("type", "css")
        return LocatorCandidate(
            locator_type=LocatorType(loc_type),
            value=locator_dict.get("value", ""),
            confidence=locator_dict.get("confidence", 1.0),
            source=source,
        )

    # ── 元素信息提取（用于自愈） ──

    async def get_element_attributes(self, selector: str) -> dict[str, str]:
        """
        获取元素的所有属性（用于自愈 L1 属性组合）

        Args:
            selector: CSS 选择器

        Returns:
            属性字典
        """
        if not self._page:
            return {}

        try:
            attrs = await self._page.evaluate(f"""
                () => {{
                    const el = document.querySelector('{selector}');
                    if (!el) return {{}};
                    const attrs = {{}};
                    for (const attr of el.attributes) {{
                        attrs[attr.name] = attr.value;
                    }}
                    attrs['_tagName'] = el.tagName.toLowerCase();
                    attrs['_textContent'] = el.textContent?.trim()?.substring(0, 100) || '';
                    return attrs;
                }}
            """)
            return attrs or {}
        except Exception as e:
            logger.debug(f"Failed to get element attributes: {e}")
            return {}

    async def get_page_dom_summary(self) -> dict[str, Any]:
        """
        获取页面 DOM 摘要（用于自愈 L2 相对定位）

        Returns:
            DOM 摘要信息
        """
        if not self._page:
            return {}

        try:
            summary = await self._page.evaluate("""
                () => {
                    const interactive = document.querySelectorAll(
                        'a, button, input, select, textarea, [role="button"], [role="link"], [role="tab"]'
                    );
                    const elements = [];
                    for (const el of interactive) {
                        elements.push({
                            tag: el.tagName.toLowerCase(),
                            id: el.id || '',
                            classes: el.className || '',
                            text: el.textContent?.trim()?.substring(0, 50) || '',
                            type: el.type || '',
                            role: el.getAttribute('role') || '',
                            ariaLabel: el.getAttribute('aria-label') || '',
                            dataTestId: el.getAttribute('data-testid') || '',
                            href: el.href || '',
                        });
                    }
                    return {
                        url: window.location.href,
                        title: document.title,
                        interactiveCount: interactive.length,
                        elements: elements.slice(0, 100),  // 限制数量
                    };
                }
            """)
            return summary or {}
        except Exception as e:
            logger.debug(f"Failed to get DOM summary: {e}")
            return {}
