"""
S5.2 - 四层自愈定位器
======================
定位失败时按层级自动恢复：属性组合→相对定位→AI推理→人工标记

专利点：
- 四层递进式自愈策略（L1属性组合→L2相对定位→L3 AI推理→L4人工标记）
- 自愈置信度评估与历史学习（记录自愈结果，优先使用历史成功策略）
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Optional, TYPE_CHECKING

from .locator_engine import LocatorEngine, LocatorCandidate, LocatorResult, LocatorType

if TYPE_CHECKING:
    from playwright.async_api import Page

logger = logging.getLogger(__name__)


class HealLevel(str, Enum):
    """自愈层级"""
    LEVEL_1 = "attribute_combo"     # 属性组合
    LEVEL_2 = "relative_position"   # 相对定位
    LEVEL_3 = "ai_inference"        # AI推理
    LEVEL_4 = "manual_flag"         # 人工标记


class ElementStatus(str, Enum):
    """元素状态"""
    LOCATOR_BROKEN = "LOCATOR_BROKEN"
    PASS_WITH_HEAL = "PASS_WITH_HEAL"
    PASS = "PASS"


@dataclass
class HealAttempt:
    """自愈尝试记录"""
    level: HealLevel
    success: bool = False
    new_locator: Optional[LocatorCandidate] = None
    confidence: float = 0.0
    details: str = ""


@dataclass
class SelfHealResult:
    """自愈结果"""
    original_locator: Optional[LocatorCandidate] = None
    element_status: ElementStatus = ElementStatus.LOCATOR_BROKEN
    heal_applied: bool = False
    heal_level: Optional[HealLevel] = None
    healed_locator: Optional[LocatorCandidate] = None
    attempts: list[HealAttempt] = field(default_factory=list)
    should_flag_manual: bool = False


class SelfHealingLocator:
    """
    S5.2 四层自愈定位器
    
    当主定位器失效时，按以下顺序尝试恢复：
    L1: 属性组合 — 组合元素的其他属性（class+text+parent）
    L2: 相对定位 — 基于邻近稳定元素定位
    L3: AI推理 — 基于页面结构和语义推理
    L4: 人工标记 — 标记需人工修复，用例 PASS_WITH_HEAL 继续
    """

    def __init__(self, locator_engine: LocatorEngine | None = None) -> None:
        self.engine = locator_engine or LocatorEngine()
        self.heal_history: list[SelfHealResult] = []
        # 历史学习：记录曾经成功的自愈策略
        self._heal_knowledge: dict[str, HealLevel] = {}

    async def heal(
        self,
        failed_locator: LocatorCandidate,
        page_context: dict[str, Any] | None = None,
    ) -> SelfHealResult:
        """
        执行四层自愈

        Args:
            failed_locator: 失败的定位器
            page_context: 页面上下文信息

        Returns:
            SelfHealResult 自愈结果
        """
        result = SelfHealResult(original_locator=failed_locator)

        # 先查历史知识：如果之前同样类型的定位器自愈成功过，优先尝试该层级
        preferred_order = self._get_preferred_order(failed_locator)

        for level in preferred_order:
            attempt_method = {
                HealLevel.LEVEL_1: self._heal_level1,
                HealLevel.LEVEL_2: self._heal_level2,
                HealLevel.LEVEL_3: self._heal_level3,
            }.get(level)

            if attempt_method is None:
                continue  # L4 在最后单独处理

            attempt = await attempt_method(failed_locator, page_context)
            result.attempts.append(attempt)

            if attempt.success:
                result.heal_applied = True
                result.heal_level = level
                result.healed_locator = attempt.new_locator
                result.element_status = ElementStatus.PASS_WITH_HEAL
                # 记录学习
                self._heal_knowledge[failed_locator.locator_type.value] = level
                self.heal_history.append(result)
                return result

        # L4: 人工标记
        result.element_status = ElementStatus.LOCATOR_BROKEN
        result.should_flag_manual = True
        result.attempts.append(HealAttempt(
            level=HealLevel.LEVEL_4,
            success=False,
            details="四层自愈均失败，需人工修复定位器",
        ))
        self.heal_history.append(result)
        return result

    def _get_preferred_order(self, failed_locator: LocatorCandidate) -> list[HealLevel]:
        """根据历史知识调整自愈顺序"""
        default_order = [
            HealLevel.LEVEL_1,
            HealLevel.LEVEL_2,
            HealLevel.LEVEL_3,
        ]

        # 如果历史中有该类型定位器的成功自愈记录，优先尝试
        loc_type = failed_locator.locator_type.value
        preferred_level = self._heal_knowledge.get(loc_type)
        if preferred_level and preferred_level in default_order:
            default_order.remove(preferred_level)
            default_order.insert(0, preferred_level)

        return default_order

    # ── L1: 属性组合 ──

    async def _heal_level1(
        self,
        failed: LocatorCandidate,
        context: dict[str, Any] | None,
    ) -> HealAttempt:
        """
        L1: 属性组合自愈
        
        策略：
        1. 从 context 获取元素已知属性
        2. 组合属性构建 CSS 选择器
        3. 验证新选择器的唯一性
        """
        if not self.engine._page or not context:
            return HealAttempt(
                level=HealLevel.LEVEL_1,
                success=False,
                details="No page or context available",
            )

        page = self.engine._page

        # 尝试基于元素描述信息的组合定位
        # 从 context 中提取可用的属性信息
        tag = context.get("tagName", context.get("tag", ""))
        text = context.get("text", context.get("textContent", ""))
        css_class = context.get("class", context.get("className", ""))
        role = context.get("role", "")
        aria_label = context.get("ariaLabel", "")
        data_testid = context.get("dataTestId", "")

        # 按优先级组合尝试
        candidates: list[tuple[LocatorCandidate, float]] = []

        # 1. data-testid 优先
        if data_testid:
            candidates.append((
                LocatorCandidate(LocatorType.DATA_TESTID, data_testid, 0.95, "healed-L1"),
                0.95,
            ))

        # 2. aria-label
        if aria_label:
            candidates.append((
                LocatorCandidate(LocatorType.ARIA_LABEL, aria_label, 0.9, "healed-L1"),
                0.9,
            ))

        # 3. role + text 组合
        if role and text:
            candidates.append((
                LocatorCandidate(LocatorType.ROLE, f"{role}[name={text}]", 0.85, "healed-L1"),
                0.85,
            ))

        # 4. tag + class 组合
        if tag and css_class:
            first_class = css_class.split()[0] if css_class else ""
            if first_class:
                css_selector = f"{tag}.{first_class}"
                candidates.append((
                    LocatorCandidate(LocatorType.CSS, css_selector, 0.7, "healed-L1"),
                    0.7,
                ))

        # 5. 精确文本匹配
        if text and len(text) < 50:
            candidates.append((
                LocatorCandidate(LocatorType.TEXT, text, 0.65, "healed-L1"),
                0.65,
            ))

        # 逐一验证
        for candidate, confidence in candidates:
            found, count = await self.engine._try_locate(candidate)
            if found and count == 1:
                candidate.confidence = confidence
                return HealAttempt(
                    level=HealLevel.LEVEL_1,
                    success=True,
                    new_locator=candidate,
                    confidence=confidence,
                    details=f"属性组合成功: {candidate.locator_type.value}={candidate.value}",
                )

        return HealAttempt(
            level=HealLevel.LEVEL_1,
            success=False,
            details=f"属性组合未找到唯一匹配，尝试了{len(candidates)}个候选",
        )

    # ── L2: 相对定位 ──

    async def _heal_level2(
        self,
        failed: LocatorCandidate,
        context: dict[str, Any] | None,
    ) -> HealAttempt:
        """
        L2: 相对定位自愈
        
        策略：
        1. 获取页面交互元素列表
        2. 根据 context 中的文本/位置找邻近锚点
        3. 构建基于锚点的 XPath 相对路径
        """
        if not self.engine._page:
            return HealAttempt(
                level=HealLevel.LEVEL_2,
                success=False,
                details="No page available",
            )

        dom_summary = await self.engine.get_page_dom_summary()
        if not dom_summary or not dom_summary.get("elements"):
            return HealAttempt(
                level=HealLevel.LEVEL_2,
                success=False,
                details="DOM summary unavailable",
            )

        # 从 context 获取元素描述
        target_text = (context or {}).get("text", (context or {}).get("textContent", ""))
        target_role = (context or {}).get("role", "")
        target_tag = (context or {}).get("tagName", (context or {}).get("tag", ""))

        # 在页面交互元素中查找匹配
        elements = dom_summary.get("elements", [])
        matches: list[dict[str, Any]] = []

        for el in elements:
            score = 0.0
            if target_text and el.get("text") and target_text in el["text"]:
                score += 0.4
            if target_role and el.get("role") == target_role:
                score += 0.3
            if target_tag and el.get("tag") == target_tag:
                score += 0.2
            if el.get("dataTestId"):
                score += 0.1  # 有 testid 的元素更稳定

            if score > 0.3:
                matches.append({**el, "score": score})

        # 按分数排序
        matches.sort(key=lambda x: x["score"], reverse=True)

        # 验证最佳匹配
        page = self.engine._page
        for match in matches[:3]:  # 只尝试前3个
            tag = match.get("tag", "")
            text = match.get("text", "")
            el_id = match.get("id", "")

            # 构建定位器
            if el_id:
                xpath = f"//{tag}[@id='{el_id}']"
            elif text:
                xpath = f"//{tag}[contains(text(),'{text[:30]}')]"
            else:
                continue

            candidate = LocatorCandidate(
                LocatorType.XPATH, xpath, match["score"], "healed-L2"
            )
            found, count = await self.engine._try_locate(candidate)
            if found and count == 1:
                return HealAttempt(
                    level=HealLevel.LEVEL_2,
                    success=True,
                    new_locator=candidate,
                    confidence=match["score"],
                    details=f"相对定位成功: xpath={xpath}",
                )

        return HealAttempt(
            level=HealLevel.LEVEL_2,
            success=False,
            details=f"相对定位未找到匹配，扫描了{len(elements)}个元素",
        )

    # ── L3: AI推理 ──

    async def _heal_level3(
        self,
        failed: LocatorCandidate,
        context: dict[str, Any] | None,
    ) -> HealAttempt:
        """
        L3: AI推理自愈
        
        策略：
        1. 收集页面完整 DOM 快照
        2. 结合失败的定位器信息和页面上下文
        3. 调用 LLM 推理元素位置
        4. 返回推理结果定位器
        
        注意：当前为框架实现，LLM 调用需要配置 API key
        """
        if not self.engine._page:
            return HealAttempt(
                level=HealLevel.LEVEL_3,
                success=False,
                details="No page available",
            )

        # 获取页面上下文用于 AI 推理
        dom_summary = await self.engine.get_page_dom_summary()
        vue_info = {}
        if self.engine._runtime_injected:
            vue_info = {"vue_components": self.engine._vue_components}

        # AI 推理接口（需要外部 LLM 配置）
        # 当前返回占位结果，实际使用时需要接入 LLM
        ai_context = {
            "failed_locator": failed.to_dict(),
            "element_context": context,
            "dom_summary": dom_summary,
            "vue_info": vue_info,
            "page_url": dom_summary.get("url", ""),
            "page_title": dom_summary.get("title", ""),
        }

        # TODO: 接入 LLM API 进行推理
        # prompt = f"Given this page context: {json.dumps(ai_context)}, find the element matching: {failed_locator.value}"
        # result = await llm_client.chat(prompt)

        return HealAttempt(
            level=HealLevel.LEVEL_3,
            success=False,
            details="AI推理需要配置LLM API，当前为框架占位",
        )

    # ── 统计 ──

    def get_heal_statistics(self) -> dict[str, Any]:
        """获取自愈统计"""
        total = len(self.heal_history)
        healed = sum(1 for h in self.heal_history if h.heal_applied)
        by_level: dict[str, int] = {}
        for h in self.heal_history:
            if h.heal_level:
                by_level[h.heal_level.value] = by_level.get(h.heal_level.value, 0) + 1
        return {
            "total_attempts": total,
            "healed": healed,
            "heal_rate": round(healed / max(total, 1), 2),
            "by_level": by_level,
            "knowledge_base": dict(self._heal_knowledge),
        }
