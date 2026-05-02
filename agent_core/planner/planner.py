"""
Planner 规划器
==============
基于 LLM 的任务分解与动态调度

核心能力：
1. 将用户任务分解为可执行步骤
2. 根据项目类型动态调整执行策略
3. 基于中间结果重新规划（回退/跳过/补充）
4. 生成可追踪的执行计划
"""

import json
import logging
import time
from dataclasses import dataclass, field
from typing import Any, Optional

from ..llm.base import BaseLLM, LLMResponse
from ..memory.manager import MemoryManager

logger = logging.getLogger(__name__)


@dataclass
class PlanStep:
    """计划步骤"""
    id: str
    description: str
    tool: str = ""                    # 目标工具名
    stage: str = ""                   # 所属阶段 S1-S10
    dependencies: list[str] = field(default_factory=list)  # 依赖的步骤ID
    parameters: dict = field(default_factory=dict)         # 建议参数
    priority: int = 0                 # 优先级（0最高）
    status: str = "pending"           # pending/running/completed/failed/skipped
    condition: str = ""               # 执行条件描述
    fallback: str = ""                # 失败时的回退策略
    result_summary: str = ""          # 执行结果摘要
    
    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "description": self.description,
            "tool": self.tool,
            "stage": self.stage,
            "priority": self.priority,
            "status": self.status,
            "condition": self.condition,
            "fallback": self.fallback,
        }


@dataclass
class Plan:
    """执行计划"""
    task: str                          # 原始任务描述
    steps: list[PlanStep] = field(default_factory=list)
    strategy: str = "sequential"       # sequential / adaptive / focused
    project_type: str = ""
    created_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)
    
    @property
    def total_steps(self) -> int:
        return len(self.steps)
    
    @property
    def completed_steps(self) -> int:
        return sum(1 for s in self.steps if s.status == "completed")
    
    @property
    def failed_steps(self) -> int:
        return sum(1 for s in self.steps if s.status == "failed")
    
    @property
    def pending_steps(self) -> list[PlanStep]:
        return [s for s in self.steps if s.status == "pending"]
    
    @property
    def next_step(self) -> Optional[PlanStep]:
        """获取下一个可执行的步骤（依赖已满足）"""
        completed_ids = {s.id for s in self.steps if s.status == "completed"}
        for step in self.steps:
            if step.status != "pending":
                continue
            # 检查依赖
            if all(dep_id in completed_ids for dep_id in step.dependencies):
                return step
        return None
    
    def get_steps_by_stage(self, stage: str) -> list[PlanStep]:
        """获取指定阶段的步骤"""
        return [s for s in self.steps if s.stage == stage]
    
    def get_progress_text(self) -> str:
        """获取进度文本"""
        lines = []
        for step in self.steps:
            status_map = {
                "pending": "[ ]",
                "running": "[>]",
                "completed": "[OK]",
                "failed": "[!!]",
                "skipped": "[--]",
            }
            icon = status_map.get(step.status, "[?]")
            tool_hint = f" ({step.tool})" if step.tool else ""
            lines.append(f"  {icon} {step.id}: {step.description}{tool_hint}")
        return "\n".join(lines)
    
    def to_prompt_text(self) -> str:
        """转换为可注入 Prompt 的文本
        
        v2.0.3 优化：只输出 pending/failed 步骤，已完成步骤压缩为1行摘要。
        避免计划随步骤增多越来越大，浪费 token。
        """
        completed = [s for s in self.steps if s.status == "completed"]
        pending = [s for s in self.steps if s.status == "pending"]
        failed = [s for s in self.steps if s.status == "failed"]
        running = [s for s in self.steps if s.status == "running"]
        
        parts = [
            f"任务: {self.task}",
            f"策略: {self.strategy}",
            f"进度: {self.completed_steps}/{self.total_steps}",
        ]
        
        # 已完成：仅一行摘要
        if completed:
            completed_ids = ", ".join(s.id for s in completed)
            parts.append(f"✅ 已完成({len(completed)}步): {completed_ids}")
        
        # 执行中
        if running:
            parts.append("")
            parts.append("▶ 执行中:")
            for s in running:
                tool_hint = f" ({s.tool})" if s.tool else ""
                parts.append(f"  [>] {s.id}: {s.description}{tool_hint}")
        
        # 失败（需要关注）
        if failed:
            parts.append("")
            parts.append("❌ 失败步骤:")
            for s in failed:
                tool_hint = f" ({s.tool})" if s.tool else ""
                parts.append(f"  [!!] {s.id}: {s.description}{tool_hint}")
        
        # 待完成
        if pending:
            parts.append("")
            parts.append("⏳ 待完成:")
            for s in pending:
                tool_hint = f" ({s.tool})" if s.tool else ""
                dep_hint = f" [依赖:{','.join(s.dependencies)}]" if s.dependencies else ""
                parts.append(f"  [ ] {s.id}: {s.description}{tool_hint}{dep_hint}")
        elif not failed and not running:
            parts.append("（所有步骤已完成）")
        
        return "\n".join(parts)


class Planner:
    """
    规划器
    
    工作方式：
    1. 接收任务 → 生成初始计划
    2. 执行过程中根据观察结果动态调整
    3. 失败时触发重新规划
    """
    
    def __init__(self, llm: BaseLLM, memory: MemoryManager):
        self.llm = llm
        self.memory = memory
        self._plan: Optional[Plan] = None
    
    @property
    def plan(self) -> Optional[Plan]:
        return self._plan
    
    # ========== 计划生成 ==========
    
    def create_plan(self, task: str, project_type: str = "", config_info: dict | None = None) -> Plan:
        """
        创建执行计划
        
        Args:
            task: 任务描述
            project_type: 项目类型 (internal/external/saas/financial)
            config_info: 配置信息（可选，辅助决策）
        
        Returns:
            Plan 执行计划
        """
        # 1. 尝试使用 LLM 生成计划
        plan = self._llm_plan(task, project_type, config_info)
        
        if plan is None:
            # LLM 不可用时使用规则引擎
            plan = self._rule_based_plan(task, project_type)
        
        self._plan = plan
        
        # 记录到记忆
        self.memory.record_plan(
            f"为任务 '{task}' 创建计划，共 {plan.total_steps} 步，策略: {plan.strategy}",
            steps=[s.to_dict() for s in plan.steps],
        )
        
        # 同步到工作记忆的待办列表
        self.memory.working.set_todos([s.to_dict() for s in plan.steps])
        
        return plan
    
    def _llm_plan(self, task: str, project_type: str, config_info: dict | None = None) -> Optional[Plan]:
        """使用 LLM 生成计划"""
        # 获取记忆上下文
        memory_context = self.memory.get_relevant_context(task=task, project_type=project_type)
        
        # 构建提示
        prompt = self._build_plan_prompt(task, project_type, config_info, memory_context)
        
        try:
            # DummyLLM 保护：规划时不消耗步骤索引
            if hasattr(self.llm, 'enter_planning_mode'):
                self.llm.enter_planning_mode()
            
            response = self.llm.chat(
                messages=[{"role": "user", "content": prompt}],
                temperature=0.2,  # 低温度，确保计划结构化
                max_tokens=2048,
            )
        finally:
            # 退出规划模式
            if hasattr(self.llm, 'exit_planning_mode'):
                self.llm.exit_planning_mode()
        
        try:            
            if response.finish_reason.value == "error":
                logger.warning(f"LLM 计划生成失败: {response.content}")
                return None
            
            # 解析 LLM 输出为 Plan
            return self._parse_plan_response(response.content, task, project_type)
            
        except Exception as e:
            logger.warning(f"LLM 计划生成异常: {e}")
            return None
    
    def _build_plan_prompt(
        self,
        task: str,
        project_type: str,
        config_info: dict | None,
        memory_context: str,
    ) -> str:
        """构建计划生成提示"""
        parts = [
            "你是一个软件测试规划专家。请为以下任务生成结构化的执行计划。\n",
            f"## 任务\n{task}\n",
        ]
        
        if project_type:
            parts.append(f"## 项目类型\n{project_type}\n")
        
        if config_info:
            parts.append(f"## 配置信息\n```json\n{json.dumps(config_info, ensure_ascii=False, indent=2)}\n```\n")
        
        if memory_context:
            parts.append(f"## 历史经验\n{memory_context}\n")
        
        parts.append("""
## 可用工具（按阶段）

### S1 需求分析
- parse_config: 解析项目配置
- extract_requirements: 提取需求
- classify_project: 项目分类
- configure_weights: 配置评估权重
- analyze_changes: 变更分析

### S2 测试规划
- generate_strategy: 生成测试策略
- trim_scope: 裁剪测试范围
- estimate_resources: 资源估算

### S3 用例生成
- generate_api_cases: 生成接口测试用例
- generate_ui_cases: 生成UI测试用例
- generate_perf_cases: 生成性能测试场景
- generate_security_cases: 生成安全测试用例

### S4 环境准备
- check_connectivity: 连通性检测
- prebuild_auth: 预构建认证
- check_health: 健康检查

### S5-S8 执行阶段
- execute_ui_tests: 执行UI测试
- execute_api_tests: 执行接口测试
- run_performance: 运行性能测试
- analyze_stability: 稳态分析
- analyze_bottleneck: 瓶颈分析
- run_security_scan: 安全扫描
- detect_business_vulns: 业务安全检测
- filter_false_positives: 误报过滤
- build_attack_chains: 攻击链构建

### S9 评估决策
- aggregate_results: 结果聚合
- evaluate_quality: 质量评估
- assess_risk: 风险评估
- decide_release: 发布决策

### S10 报告生成
- assemble_report: 组装报告
- generate_docx: 生成Word报告
- generate_html: 生成HTML报告
- generate_dashboard: 生成Dashboard
- save_knowledge: 保存到知识库

## 输出格式

请严格输出以下 JSON 格式（不要输出其他内容）：

```json
{
  "strategy": "sequential|adaptive|focused",
  "steps": [
    {
      "id": "step_1",
      "description": "步骤描述",
      "tool": "工具名",
      "stage": "S1",
      "dependencies": [],
      "condition": "执行条件（可为空）",
      "fallback": "失败回退策略（可为空）"
    }
  ]
}
```

## 规划原则
1. S1→S2→S3→S4 是准备阶段，通常需要按序执行
2. S5-S8 是执行阶段，可根据项目类型选择性执行
3. S9 依赖所有执行阶段完成
4. S10 在 S9 完成后执行
5. 为每个步骤设置合理的失败回退
6. 根据项目类型调整侧重点（如金融项目加强安全测试）
""")
        
        return "\n".join(parts)
    
    def _parse_plan_response(self, content: str, task: str, project_type: str) -> Optional[Plan]:
        """解析 LLM 响应为 Plan"""
        # 提取 JSON
        json_str = content
        
        # 尝试从 markdown 代码块中提取
        if "```json" in json_str:
            start = json_str.find("```json") + 7
            end = json_str.find("```", start)
            json_str = json_str[start:end].strip()
        elif "```" in json_str:
            start = json_str.find("```") + 3
            end = json_str.find("```", start)
            json_str = json_str[start:end].strip()
        
        try:
            data = json.loads(json_str)
        except json.JSONDecodeError:
            logger.warning("计划 JSON 解析失败")
            return None
        
        steps = []
        for i, step_data in enumerate(data.get("steps", [])):
            steps.append(PlanStep(
                id=step_data.get("id", f"step_{i+1}"),
                description=step_data.get("description", ""),
                tool=step_data.get("tool", ""),
                stage=step_data.get("stage", ""),
                dependencies=step_data.get("dependencies", []),
                condition=step_data.get("condition", ""),
                fallback=step_data.get("fallback", ""),
                priority=i,
            ))
        
        return Plan(
            task=task,
            steps=steps,
            strategy=data.get("strategy", "adaptive"),
            project_type=project_type,
        )
    
    def _rule_based_plan(self, task: str, project_type: str) -> Plan:
        """基于规则的计划生成（LLM 不可用时的后备）"""
        
        # 根据项目类型确定执行策略
        if project_type == "financial":
            strategy = "focused"
        elif project_type in ("internal", "external"):
            strategy = "sequential"
        else:
            strategy = "adaptive"
        
        # 标准执行步骤
        steps = [
            PlanStep(id="step_1", description="解析项目配置", tool="parse_config", stage="S1", priority=0),
            PlanStep(id="step_2", description="项目分类", tool="classify_project", stage="S1", dependencies=["step_1"], priority=1),
            PlanStep(id="step_3", description="配置评估权重", tool="configure_weights", stage="S1", dependencies=["step_2"], priority=2),
            PlanStep(id="step_4", description="生成测试策略", tool="generate_strategy", stage="S2", dependencies=["step_3"], priority=3),
            PlanStep(id="step_5", description="裁剪测试范围", tool="trim_scope", stage="S2", dependencies=["step_4"], priority=4),
            PlanStep(id="step_6", description="生成接口测试用例", tool="generate_api_cases", stage="S3", dependencies=["step_5"], priority=5),
            PlanStep(id="step_7", description="生成UI测试用例", tool="generate_ui_cases", stage="S3", dependencies=["step_5"], priority=6),
            PlanStep(id="step_8", description="生成性能测试场景", tool="generate_perf_cases", stage="S3", dependencies=["step_5"], priority=7),
            PlanStep(id="step_9", description="生成安全测试用例", tool="generate_security_cases", stage="S3", dependencies=["step_5"], priority=8),
            PlanStep(id="step_10", description="连通性检测", tool="check_connectivity", stage="S4", dependencies=["step_6"], priority=9),
            PlanStep(id="step_11", description="预构建认证", tool="prebuild_auth", stage="S4", dependencies=["step_10"], priority=10),
        ]
        
        # 执行阶段（根据项目类型选择性添加）
        if project_type != "api_only":
            steps.append(PlanStep(id="step_12", description="执行UI自动化测试", tool="execute_ui_tests", stage="S5", dependencies=["step_11"], priority=11,
                                  condition="项目有Web界面", fallback="跳过UI测试"))
        
        steps.append(PlanStep(id="step_13", description="执行接口自动化测试", tool="execute_api_tests", stage="S6", dependencies=["step_11"], priority=12))
        
        steps.extend([
            PlanStep(id="step_14", description="运行性能测试", tool="run_performance", stage="S7", dependencies=["step_13"], priority=13,
                     condition="项目需要性能测试", fallback="跳过性能测试"),
            PlanStep(id="step_15", description="稳态分析", tool="analyze_stability", stage="S7", dependencies=["step_14"], priority=14),
            PlanStep(id="step_16", description="瓶颈分析", tool="analyze_bottleneck", stage="S7", dependencies=["step_15"], priority=15),
        ])
        
        # 安全测试（金融项目加强）
        sec_condition = "" if project_type == "financial" else "项目需要安全测试"
        steps.extend([
            PlanStep(id="step_17", description="运行安全扫描", tool="run_security_scan", stage="S8", dependencies=["step_11"], priority=16,
                     condition=sec_condition, fallback="跳过安全扫描"),
            PlanStep(id="step_18", description="检测业务安全漏洞", tool="detect_business_vulns", stage="S8", dependencies=["step_17"], priority=17),
            PlanStep(id="step_19", description="过滤误报", tool="filter_false_positives", stage="S8", dependencies=["step_18"], priority=18),
            PlanStep(id="step_20", description="构建攻击链", tool="build_attack_chains", stage="S8", dependencies=["step_19"], priority=19),
        ])
        
        # 评估 + 报告
        steps.extend([
            PlanStep(id="step_21", description="聚合测试结果", tool="aggregate_results", stage="S9",
                     dependencies=["step_12", "step_13", "step_14", "step_17"], priority=20),
            PlanStep(id="step_22", description="评估质量评分", tool="evaluate_quality", stage="S9", dependencies=["step_21"], priority=21),
            PlanStep(id="step_23", description="评估风险等级", tool="assess_risk", stage="S9", dependencies=["step_22"], priority=22),
            PlanStep(id="step_24", description="发布决策", tool="decide_release", stage="S9", dependencies=["step_23"], priority=23),
            PlanStep(id="step_25", description="组装报告章节", tool="assemble_report", stage="S10", dependencies=["step_24"], priority=24),
            PlanStep(id="step_26", description="生成Word报告", tool="generate_docx", stage="S10", dependencies=["step_25"], priority=25),
            PlanStep(id="step_27", description="生成HTML报告", tool="generate_html", stage="S10", dependencies=["step_25"], priority=26),
            PlanStep(id="step_28", description="生成Dashboard", tool="generate_dashboard", stage="S10", dependencies=["step_25"], priority=27),
            PlanStep(id="step_29", description="保存到知识库", tool="save_knowledge", stage="S10", dependencies=["step_25"], priority=28),
        ])
        
        return Plan(task=task, steps=steps, strategy=strategy, project_type=project_type)
    
    # ========== 动态调整 ==========
    
    def replan(self, reason: str, failed_step: PlanStep | None = None) -> Plan:
        """
        重新规划
        
        Args:
            reason: 重新规划的原因
            failed_step: 失败的步骤（可选）
        
        Returns:
            更新后的 Plan
        """
        if self._plan is None:
            return self.create_plan(reason)
        
        logger.info(f"重新规划: {reason}")
        
        # 记录决策
        self.memory.record_decision(
            f"重新规划: {reason}",
            reason=reason,
            source="planner",
        )
        
        # 如果有失败的步骤，应用回退策略
        if failed_step and failed_step.fallback:
            if failed_step.fallback == "跳过":
                failed_step.status = "skipped"
            elif failed_step.fallback.startswith("使用"):
                # 回退到其他工具
                alt_tool = failed_step.fallback.replace("使用", "").strip()
                failed_step.tool = alt_tool
                failed_step.status = "pending"
            elif failed_step.fallback.startswith("重试"):
                failed_step.status = "pending"
            else:
                failed_step.status = "skipped"
        elif failed_step:
            # 默认跳过失败步骤
            failed_step.status = "skipped"
        
        # 尝试用 LLM 重新规划
        new_plan = self._llm_replan(reason, failed_step)
        if new_plan:
            self._plan = new_plan
        
        self._plan.updated_at = time.time()
        
        # 同步到工作记忆
        self.memory.working.set_todos([s.to_dict() for s in self._plan.steps])
        
        return self._plan
    
    def _llm_replan(self, reason: str, failed_step: PlanStep | None = None) -> Optional[Plan]:
        """使用 LLM 重新规划"""
        if self._plan is None:
            return None
        
        current_progress = self._plan.get_progress_text()
        failed_info = ""
        if failed_step:
            failed_info = f"\n失败步骤: {failed_step.id} ({failed_step.tool}) - {failed_step.description}\n回退策略: {failed_step.fallback}"
        
        prompt = f"""当前执行计划遇到问题，需要重新规划。

## 重新规划原因
{reason}
{failed_info}

## 当前计划进度
{current_progress}

## 要求
1. 保留已完成的步骤
2. 调整受影响的后续步骤
3. 为新步骤设置合理的依赖
4. 输出完整的更新后计划（JSON格式，与创建计划时相同）

请输出更新后的计划 JSON："""

        try:
            # DummyLLM 保护：重新规划时不消耗步骤索引
            if hasattr(self.llm, 'enter_planning_mode'):
                self.llm.enter_planning_mode()
            
            response = self.llm.chat(
                messages=[{"role": "user", "content": prompt}],
                temperature=0.2,
                max_tokens=2048,
            )
        finally:
            if hasattr(self.llm, 'exit_planning_mode'):
                self.llm.exit_planning_mode()
        
        try:            
            if response.finish_reason.value == "error":
                return None
            
            new_plan = self._parse_plan_response(response.content, self._plan.task, self._plan.project_type)
            if new_plan:
                # 保留已完成步骤的状态
                for old_step in self._plan.steps:
                    if old_step.status in ("completed", "skipped"):
                        for new_step in new_plan.steps:
                            if new_step.id == old_step.id:
                                new_step.status = old_step.status
                                new_step.result_summary = old_step.result_summary
                return new_plan
            
        except Exception as e:
            logger.warning(f"LLM 重新规划异常: {e}")
        
        return None
    
    # ========== 步骤更新 ==========
    
    def update_step(self, step_id: str, status: str, result_summary: str = ""):
        """更新步骤状态"""
        if self._plan is None:
            return
        
        for step in self._plan.steps:
            if step.id == step_id:
                step.status = status
                step.result_summary = result_summary
                break
        
        # 同步到工作记忆
        self.memory.working.update_todo(step_id, status, result_summary)
    
    def get_next_tool(self) -> Optional[PlanStep]:
        """获取下一个应执行的步骤"""
        if self._plan is None:
            return None
        return self._plan.next_step
    
    def should_replan(self, tool_name: str, success: bool, error: str = "") -> bool:
        """
        判断是否需要重新规划
        
        规则：
        - S1-S4 失败 → 必须重新规划
        - 连续 3 次失败 → 重新规划
        - 关键工具失败 → 重新规划
        """
        # 关键准备阶段工具失败
        critical_tools = {"parse_config", "check_connectivity", "aggregate_results"}
        if not success and tool_name in critical_tools:
            return True
        
        # 检查最近错误数
        recent_errors = self.memory.short_term.get_recent_errors(limit=5)
        if len(recent_errors) >= 3:
            return True
        
        return False
