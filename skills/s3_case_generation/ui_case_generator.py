"""
S3.2 - UI用例生成器
====================
从页面需求生成UI自动化测试用例
"""

from dataclasses import dataclass, field


@dataclass
class UILocator:
    """UI定位器"""
    type: str          # css / xpath / data-testid / text / role
    value: str         # 定位器值
    name: str = ""     # 元素名称
    fallback: list = field(default_factory=list)  # 备选定位器


@dataclass
class UIAction:
    """UI操作"""
    type: str          # click / fill / select / hover / wait / assert / screenshot
    locator: UILocator = None
    value: str = ""     # 输入值（fill时使用）
    timeout: int = 5000  # 超时时间(ms)


@dataclass
class UITestCase:
    """UI测试用例"""
    case_id: str
    name: str
    priority: str = "P1"
    page_url: str = ""
    preconditions: list = field(default_factory=list)
    steps: list = field(default_factory=list)  # UIAction列表
    expected_results: list = field(default_factory=list)
    tags: list = field(default_factory=list)


class UICaseGenerator:
    """
    S3.2 UI用例生成器
    从需求生成UI自动化测试用例
    """

    def __init__(self):
        self.cases: list[UITestCase] = []
        self._case_counter = 0

    def generate_from_requirements(self, requirements: list) -> list[UITestCase]:
        """
        从需求列表生成UI测试用例

        Args:
            requirements: 需求列表

        Returns:
            UI测试用例列表
        """
        for req in requirements:
            pages = self._get_field(req, "related_pages", [])
            if pages:
                for page in pages:
                    case = self._generate_page_case(req, page)
                    self.cases.append(case)
        return self.cases

    def generate_from_page_specs(self, page_specs: list[dict]) -> list[UITestCase]:
        """
        从页面规格生成用例

        Args:
            page_specs: 页面规格列表，包含url/elements/actions
        """
        for spec in page_specs:
            case = self._generate_from_spec(spec)
            self.cases.append(case)
        return self.cases

    def _generate_page_case(self, requirement, page: str) -> UITestCase:
        """为单个页面需求生成用例"""
        self._case_counter += 1
        req_title = self._get_field(requirement, "title", "未命名需求")

        return UITestCase(
            case_id=f"UI-{self._case_counter:04d}",
            name=f"[{page}] {req_title}",
            priority=self._get_field(requirement, "priority", "P1"),
            page_url=page,
            steps=[
                UIAction(type="wait", locator=UILocator(type="css", value="body"), timeout=5000),
                UIAction(type="screenshot"),
            ],
            expected_results=self._get_field(requirement, "acceptance_criteria", []),
        )

    def _generate_from_spec(self, spec: dict) -> UITestCase:
        """从页面规格生成用例"""
        self._case_counter += 1
        url = spec.get("url", "")
        name = spec.get("name", url)

        steps = []
        for action in spec.get("actions", []):
            locator = None
            if "locator" in action:
                loc_raw = action["locator"]
                locator = UILocator(
                    type=loc_raw.get("type", "css"),
                    value=loc_raw.get("value", ""),
                    name=loc_raw.get("name", ""),
                )
            steps.append(UIAction(
                type=action.get("type", "click"),
                locator=locator,
                value=action.get("value", ""),
            ))

        return UITestCase(
            case_id=f"UI-{self._case_counter:04d}",
            name=name,
            priority=spec.get("priority", "P1"),
            page_url=url,
            steps=steps,
        )

    def _get_field(self, item, field_name, default):
        if hasattr(item, field_name):
            val = getattr(item, field_name)
            return val.value if hasattr(val, "value") else val
        return item.get(field_name, default) if isinstance(item, dict) else default
