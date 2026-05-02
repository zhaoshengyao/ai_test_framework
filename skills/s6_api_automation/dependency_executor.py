"""
S6.1 - 依赖图执行引擎
======================
拓扑排序 + 依赖解析 + 并行执行无依赖用例
"""

from dataclasses import dataclass, field
from typing import Optional
from enum import Enum
from collections import defaultdict


class ExecutionState(Enum):
    PENDING = "pending"
    RUNNING = "running"
    PASSED = "passed"
    FAILED = "failed"
    SKIPPED = "skipped"       # 依赖失败导致跳过
    SCRIPT_OBSOLETE = "script_obsolete"  # 脚本过期


@dataclass
class CaseNode:
    """用例节点（依赖图中的节点）"""
    case_id: str
    dependencies: list = field(default_factory=list)
    chain_group: str = ""
    state: ExecutionState = ExecutionState.PENDING
    result: dict = field(default_factory=dict)
    execution_order: int = 0


@dataclass
class DependencyGraphResult:
    """依赖图执行结果"""
    total_cases: int = 0
    passed: int = 0
    failed: int = 0
    skipped: int = 0
    script_obsolete: int = 0
    execution_order: list = field(default_factory=list)  # 拓扑排序结果
    parallel_groups: list = field(default_factory=list)   # 可并行组


class DependencyExecutor:
    """
    S6.1 依赖图执行引擎
    基于拓扑排序执行有依赖关系的API用例
    """

    def __init__(self):
        self.nodes: dict[str, CaseNode] = {}
        self.adjacency: dict[str, list] = defaultdict(list)
        self.in_degree: dict[str, int] = defaultdict(int)

    def build_graph(self, cases: list[dict]) -> None:
        """
        构建依赖图

        Args:
            cases: API测试用例列表
        """
        self.nodes.clear()
        self.adjacency.clear()
        self.in_degree.clear()

        for case in cases:
            # 兼容 LLM 生成的 test_id 和标准 case_id
            case_id = case.get("case_id", "") or case.get("test_id", "")
            deps = case.get("dependencies", [])
            chain_group = case.get("chain_group", "")

            node = CaseNode(
                case_id=case_id,
                dependencies=deps,
                chain_group=chain_group,
            )
            self.nodes[case_id] = node
            self.in_degree[case_id] = len(deps)

            for dep in deps:
                self.adjacency[dep].append(case_id)

    def topological_sort(self) -> list[str]:
        """
        拓扑排序，确定执行顺序

        Returns:
            排序后的case_id列表
        """
        from collections import deque

        queue = deque()
        for node_id in self.nodes:
            if self.in_degree[node_id] == 0:
                queue.append(node_id)

        order = []
        while queue:
            node_id = queue.popleft()
            order.append(node_id)

            for neighbor in self.adjacency[node_id]:
                self.in_degree[neighbor] -= 1
                if self.in_degree[neighbor] == 0:
                    queue.append(neighbor)

        # 检测循环依赖
        if len(order) != len(self.nodes):
            remaining = set(self.nodes.keys()) - set(order)
            raise ValueError(f"检测到循环依赖，涉及用例: {remaining}")

        # 记录执行顺序
        for i, node_id in enumerate(order):
            self.nodes[node_id].execution_order = i

        return order

    def get_parallel_groups(self) -> list[list[str]]:
        """
        获取可并行执行的用例组
        同一层级的无依赖用例可并行

        Returns:
            并行组列表
        """
        order = self.topological_sort()
        groups = []
        current_group = []
        current_deps = set()

        for node_id in order:
            node = self.nodes[node_id]
            # 如果当前用例的依赖已在之前的组中，可以加入当前组
            if not node.dependencies or all(d in current_deps for d in node.dependencies):
                current_group.append(node_id)
            else:
                if current_group:
                    groups.append(current_group)
                current_group = [node_id]
            current_deps.add(node_id)

        if current_group:
            groups.append(current_group)

        return groups

    def execute(self, cases: list[dict]) -> DependencyGraphResult:
        """
        执行依赖图中的所有用例

        Args:
            cases: API测试用例列表

        Returns:
            DependencyGraphResult 执行结果
        """
        self.build_graph(cases)
        order = self.topological_sort()
        parallel_groups = self.get_parallel_groups()

        result = DependencyGraphResult(
            total_cases=len(cases),
            execution_order=order,
            parallel_groups=parallel_groups,
        )

        # 依赖传递的变量池
        variable_pool = {}

        for node_id in order:
            node = self.nodes[node_id]

            # 检查依赖是否全部通过
            deps_passed = all(
                self.nodes[dep].state in [ExecutionState.PASSED]
                for dep in node.dependencies
                if dep in self.nodes
            )

            if not deps_passed and node.dependencies:
                node.state = ExecutionState.SKIPPED
                result.skipped += 1
                continue

            # TODO: 实际执行API用例
            # 执行时注入variable_pool中的依赖变量
            # 执行后提取响应变量到variable_pool
            node.state = ExecutionState.PASSED
            result.passed += 1

        return result
