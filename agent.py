"""
主控 Agent
==========
协调S1-S10全链路执行，管理Agent调度策略

架构：主控Agent + S5独立Agent + S6→S7串行 + S8→S9→S10串行
数据流：内存对象流转（pipeline_data） + shared JSON持久化备份

重构（v2.0.25）：
- 数据类（StageStatus / StageResult / PipelineData）
  → 拆分到 agent_core/master/data_models.py
- 阶段执行方法（_run_s1～_run_s10）
  → 拆分到 agent_core/master/stage_runner.py（StageRunner 类）
- Mock 方法（_mock_*）
  → 拆分到 agent_core/master/mock_factory.py
- 本文件保留 MasterAgent 作为薄封装，通过组合模式调用各子模块
"""

import sys
import time
import logging
from pathlib import Path
from typing import Any

from agent_core.master.data_models import StageStatus, StageResult, PipelineData
from agent_core.master.stage_runner import StageRunner
from agent_core.master.mock_factory import (
    mock_api_cases, mock_ui_cases, mock_perf_scenarios, mock_security_checks,
    mock_ui_results, mock_api_results, mock_perf_results,
    mock_stability_results, mock_bottleneck_results,
    mock_zap_results, mock_business_vulns, mock_filtered_alerts, mock_attack_chains,
)
from .shared import read_shared, write_shared, ensure_shared_dir, init_run_dir
from .agent_core.exceptions import (
    ToolError, ParameterError, DependencyNotReadyError,
    LLMError, RateLimitError, StageError, StageSkipError,
)

logger = logging.getLogger(__name__)

# ==================== Skill 导入 ====================

# S1 需求分析
from .skills.s1_requirement import (
    ConfigParser, RequirementExtractor, ProjectClassifier,
    WeightConfigurator, ChangeAnalyzer, RequirementOutput,
)

# S2 测试规划
from .skills.s2_planning import (
    StrategyGenerator, ScopeTrimmer, PriorityRanker, ResourceEstimator,
)

# S3 用例生成
from .skills.s3_case_generation import (
    APICaseGenerator, UICaseGenerator, PerfCaseGenerator,
    SecurityCaseGenerator, CaseValidator,
)

# S4 环境准备
from .skills.s4_environment import (
    ConnectivityChecker, AuthPrebuilder, HealthChecker,
)

# S5 UI自动化
from .skills.s5_ui_automation import (
    LocatorEngine, SelfHealingLocator, UIExecutionEngine,
)

# S6 接口自动化
from .skills.s6_api_automation import (
    DependencyExecutor, RequestBuilder, AssertionEngine, AuthManager,
)

# S7 性能测试
from .skills.s7_performance import (
    JMXGenerator, JMeterController, CVStabilityDetector, PartialCorrelationAnalyzer,
    HTTPEndpoint, ThreadGroupConfig, JMXConfig,
)

# S8 安全测试
from .skills.s8_security import (
    ZAPController, BusinessSecurityEngine, FalsePositiveFilter, AttackChainBuilder,
    ZAPScanConfig, ScanType, AuthType, VulnSeverity,
)

# S9 评估决策
from .skills.s9_evaluation import (
    ResultAggregator, QualityEvaluator, RiskAssessor, ReleaseDecider,
)

# S10 报告生成
from .skills.s10_report import (
    DataLoader, ReportAssembler, TemplateEngine, DashboardGenerator, DashboardConfig,
    KnowledgeStore,
)


# ==================== 主控 Agent ====================

class MasterAgent:
    """
    主控 Agent（v2.0 Pipeline 模式）——薄封装版

    实际阶段执行逻辑已委托给 StageRunner（agent_core/master/stage_runner.py）。
    本类负责：
    - 初始化所有 Skill 实例
    - 创建并注入 StageRunner
    - 提供 run() 编排入口
    - 向后兼容：重新导出 PipelineData / StageStatus / StageResult
    """

    def __init__(self, config_path: str = "", mock_mode: bool = False):
        self.config_path = config_path
        self.mock_mode = mock_mode
        self.pipeline = PipelineData()
        self.stage_results: dict = {}
        self.run_dir: Path = None

        self._init_skills()

        # 创建 StageRunner 并注入状态 + skill 实例
        self.stage_runner = StageRunner(
            pipeline=self.pipeline,
            stage_results=self.stage_results,
            mock_mode=self.mock_mode,
            config_path=self.config_path,
            run_dir=None,       # 在 run() 中更新
            log_fn=self._log,
        )
        self._inject_skills_to_runner()

    # ─────────────────────────────────────────
    # 日志
    # ─────────────────────────────────────────

    def _log(self, msg: str) -> None:
        """统一日志输出"""
        try:
            print(msg)
        except UnicodeEncodeError:
            safe_msg = msg.encode(
                getattr(sys.stdout, 'encoding', 'utf-8') or 'utf-8',
                errors='replace'
            ).decode(
                getattr(sys.stdout, 'encoding', 'utf-8') or 'utf-8',
                errors='replace'
            )
            try:
                print(safe_msg)
            except Exception:
                pass
        logger.info(msg)

    # ─────────────────────────────────────────
    # Skill 初始化
    # ─────────────────────────────────────────

    def _init_skills(self):
        """初始化各 Skill 组件"""
        # S1
        self.config_parser = ConfigParser()
        self.requirement_extractor = RequirementExtractor()
        self.project_classifier = ProjectClassifier()
        self.weight_configurator = WeightConfigurator()
        self.change_analyzer = ChangeAnalyzer()
        self.requirement_output = RequirementOutput()

        # S2
        self.strategy_generator = StrategyGenerator()
        self.scope_trimmer = ScopeTrimmer()
        self.priority_ranker = PriorityRanker()
        self.resource_estimator = ResourceEstimator()

        # S3
        self.api_case_generator = APICaseGenerator()
        self.ui_case_generator = UICaseGenerator()
        self.perf_case_generator = PerfCaseGenerator()
        self.security_case_generator = SecurityCaseGenerator()
        self.case_validator = CaseValidator()

        # S4
        self.connectivity_checker = ConnectivityChecker()
        self.auth_prebuilder = AuthPrebuilder()
        self.health_checker = HealthChecker()

        # S5
        self.locator_engine = LocatorEngine()
        self.self_healing_locator = SelfHealingLocator()
        self.ui_execution_engine = UIExecutionEngine()

        # S6
        self.dependency_executor = DependencyExecutor()
        self.request_builder = RequestBuilder()
        self.assertion_engine = AssertionEngine()
        self.auth_manager = AuthManager()

        # S7
        self.jmx_generator = JMXGenerator()
        self.jmeter_controller = JMeterController()
        self.cv_stability_detector = CVStabilityDetector()
        self.partial_corr_analyzer = PartialCorrelationAnalyzer()

        # S8
        self.zap_controller = ZAPController()
        self.business_security_engine = BusinessSecurityEngine()
        self.false_positive_filter = FalsePositiveFilter()
        self.attack_chain_builder = AttackChainBuilder()

        # S9
        self.result_aggregator = ResultAggregator()
        self.quality_evaluator = QualityEvaluator()
        self.risk_assessor = RiskAssessor()
        self.release_decider = ReleaseDecider()

        # S10
        self.data_loader = DataLoader()
        self.report_assembler = ReportAssembler()
        self.template_engine = TemplateEngine()
        self.dashboard_generator = DashboardGenerator()
        self.knowledge_store = KnowledgeStore()

    def _inject_skills_to_runner(self):
        """将所有 skill 实例注入到 stage_runner"""
        sr = self.stage_runner
        # S1
        sr.config_parser = self.config_parser
        sr.requirement_extractor = self.requirement_extractor
        sr.project_classifier = self.project_classifier
        sr.weight_configurator = self.weight_configurator
        sr.change_analyzer = self.change_analyzer
        sr.requirement_output = self.requirement_output
        # S2
        sr.strategy_generator = self.strategy_generator
        sr.scope_trimmer = self.scope_trimmer
        sr.priority_ranker = self.priority_ranker
        sr.resource_estimator = self.resource_estimator
        # S3
        sr.api_case_generator = self.api_case_generator
        sr.ui_case_generator = self.ui_case_generator
        sr.perf_case_generator = self.perf_case_generator
        sr.security_case_generator = self.security_case_generator
        sr.case_validator = self.case_validator
        # S4
        sr.connectivity_checker = self.connectivity_checker
        sr.auth_prebuilder = self.auth_prebuilder
        sr.health_checker = self.health_checker
        # S5
        sr.locator_engine = self.locator_engine
        sr.self_healing_locator = self.self_healing_locator
        sr.ui_execution_engine = self.ui_execution_engine
        # S6
        sr.dependency_executor = self.dependency_executor
        sr.request_builder = self.request_builder
        sr.assertion_engine = self.assertion_engine
        sr.auth_manager = self.auth_manager
        # S7
        sr.jmx_generator = self.jmx_generator
        sr.jmeter_controller = self.jmeter_controller
        sr.cv_stability_detector = self.cv_stability_detector
        sr.partial_corr_analyzer = self.partial_corr_analyzer
        # S8
        sr.zap_controller = self.zap_controller
        sr.business_security_engine = self.business_security_engine
        sr.false_positive_filter = self.false_positive_filter
        sr.attack_chain_builder = self.attack_chain_builder
        # S9
        sr.result_aggregator = self.result_aggregator
        sr.quality_evaluator = self.quality_evaluator
        sr.risk_assessor = self.risk_assessor
        sr.release_decider = self.release_decider
        # S10
        sr.data_loader = self.data_loader
        sr.report_assembler = self.report_assembler
        sr.template_engine = self.template_engine
        sr.dashboard_generator = self.dashboard_generator
        sr.knowledge_store = self.knowledge_store

    # ─────────────────────────────────────────
    # 委托方法（保持与原私有方法签名兼容）
    # ─────────────────────────────────────────

    def _run_s1(self, config_path: str = None) -> StageResult:
        return self.stage_runner.run_s1(config_path)

    def _run_s2(self, _=None) -> StageResult:
        return self.stage_runner.run_s2()

    def _run_s3(self, _=None) -> StageResult:
        return self.stage_runner.run_s3()

    def _run_s4(self, _=None) -> StageResult:
        return self.stage_runner.run_s4()

    def _run_s5(self) -> StageResult:
        return self.stage_runner.run_s5()

    def _run_s6(self) -> StageResult:
        return self.stage_runner.run_s6()

    def _run_s7(self) -> StageResult:
        return self.stage_runner.run_s7()

    def _run_s8(self) -> StageResult:
        return self.stage_runner.run_s8()

    def _run_s9(self) -> StageResult:
        return self.stage_runner.run_s9()

    def _run_s10(self) -> StageResult:
        return self.stage_runner.run_s10()

    def _build_domain_data_for_s9(self) -> dict:
        return self.stage_runner.build_domain_data_for_s9()

    # ─────────────────────────────────────────
    # Mock 方法（委托给 mock_factory）
    # ─────────────────────────────────────────

    def _mock_api_cases(self):
        return mock_api_cases()

    def _mock_ui_cases(self):
        return mock_ui_cases()

    def _mock_perf_scenarios(self):
        return mock_perf_scenarios()

    def _mock_security_checks(self):
        return mock_security_checks()

    def _mock_ui_results(self):
        return mock_ui_results()

    def _mock_api_results(self):
        return mock_api_results()

    def _mock_perf_results(self):
        return mock_perf_results()

    def _mock_stability_results(self):
        return mock_stability_results()

    def _mock_bottleneck_results(self):
        return mock_bottleneck_results()

    def _mock_zap_results(self):
        return mock_zap_results()

    def _mock_business_vulns(self):
        return mock_business_vulns()

    def _mock_filtered_alerts(self):
        return mock_filtered_alerts()

    def _mock_attack_chains(self):
        return mock_attack_chains()

    # ─────────────────────────────────────────
    # 主流程（编排入口，保留在原类）
    # ─────────────────────────────────────────

    def run(self, config_path: str = "") -> dict:
        """
        执行完整S1-S10测试链路

        Args:
            config_path: 配置文件路径

        Returns:
            执行结果摘要
        """
        config_path = config_path or self.config_path
        if not config_path:
            raise ValueError("未指定配置文件路径")

        ensure_shared_dir()

        # 初始化本次执行的产出目录: output/run_YYYYMMDD_HHMMSS/
        run_dir = init_run_dir()
        self.run_dir = Path(run_dir)
        self.stage_runner.run_dir = self.run_dir  # 同步给 StageRunner

        self._log("=" * 60)
        self._log("AI 全链路软件测试自动化系统 启动")
        self._log(f"  模式: {'模拟联调' if self.mock_mode else '正式执行'}")
        self._log("=" * 60)

        # S1 → S2 → S3 → S4：串行
        r1 = self._run_s1(config_path)
        if r1.status.value != "completed":
            return self._build_summary("S1 失败，终止执行")

        r2 = self._run_s2()
        if r2.status.value != "completed":
            return self._build_summary("S2 失败，终止执行")

        r3 = self._run_s3()
        if r3.status.value != "completed":
            return self._build_summary("S3 失败，终止执行")

        r4 = self._run_s4()
        if r4.status.value != "completed":
            return self._build_summary("S4 失败，终止执行")

        # S5 + S6 可并行（当前串行实现）
        r5 = self._run_s5()
        r6 = self._run_s6()

        # S7 依赖 S6 结果
        r7 = self._run_s7()

        # S8 可独立运行
        r8 = self._run_s8()

        # S9 等待 S5-S8 全部完成
        r9 = self._run_s9()
        if r9.status.value != "completed":
            return self._build_summary("S9 失败，终止执行")

        # S10 等待 S9 完成
        r10 = self._run_s10()

        return self._build_summary("全链路执行完成")

    def _build_summary(self, message: str) -> dict:
        """构建执行摘要"""
        summary = {
            "message": message,
            "total_duration": sum(r.duration_seconds for r in self.stage_results.values()),
            "stages": {},
        }
        for name, r in self.stage_results.items():
            summary["stages"][name] = {
                "status": r.status.value,
                "duration": r.duration_seconds,
                "error": r.error_message,
                "summary": r.summary,
            }
        return summary


# ==================== 向后兼容：重新导出 ====================

StageStatus = StageStatus  # noqa: F811
StageResult = StageResult  # noqa: F811
PipelineData = PipelineData  # noqa: F811
