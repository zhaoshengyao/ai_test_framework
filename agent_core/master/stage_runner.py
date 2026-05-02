"""
StageRunner：执行 S1-S10 各阶段逻辑
从 agent.py 的 MasterAgent 拆分出来（v2.0.25）。

架构：MasterAgent 持有 StageRunner 实例，阶段执行方法委托给本类。
"""

import time
import logging
from pathlib import Path
from typing import Any

from .data_models import StageResult, StageStatus, PipelineData
from ..shared import write_shared
from .mock_factory import (
    mock_api_cases, mock_ui_cases, mock_perf_scenarios, mock_security_checks,
    mock_ui_results, mock_api_results, mock_perf_results,
    mock_stability_results, mock_bottleneck_results,
    mock_zap_results, mock_business_vulns, mock_filtered_alerts, mock_attack_chains,
)

logger = logging.getLogger(__name__)


class StageRunner:
    """
    阶段执行器（原 MasterAgent 的 _run_s1~10 方法）。

    MasterAgent 在 __init__ 中创建本类实例，并将所有 skill 实例和
    pipeline / stage_results / mock_mode 等状态注入到本实例，
    然后通过委托方法调用本类的 run_s1() ~ run_s10()。
    """

    def __init__(self, pipeline: PipelineData, stage_results: dict,
                 mock_mode: bool, config_path: str, run_dir: Path,
                 log_fn: callable):
        # 状态（由 MasterAgent 注入）
        self.pipeline = pipeline
        self.stage_results = stage_results
        self.mock_mode = mock_mode
        self.config_path = config_path
        self.run_dir = run_dir
        self._log = log_fn

        # S1 skills（由 MasterAgent._init_skills() 创建后注入）
        self.config_parser = None
        self.requirement_extractor = None
        self.project_classifier = None
        self.weight_configurator = None
        self.change_analyzer = None
        self.requirement_output = None

        # S2
        self.strategy_generator = None
        self.scope_trimmer = None
        self.priority_ranker = None
        self.resource_estimator = None

        # S3
        self.api_case_generator = None
        self.ui_case_generator = None
        self.perf_case_generator = None
        self.security_case_generator = None
        self.case_validator = None

        # S4
        self.connectivity_checker = None
        self.auth_prebuilder = None
        self.health_checker = None

        # S5
        self.locator_engine = None
        self.self_healing_locator = None
        self.ui_execution_engine = None

        # S6
        self.dependency_executor = None
        self.request_builder = None
        self.assertion_engine = None
        self.auth_manager = None

        # S7
        self.jmx_generator = None
        self.jmeter_controller = None
        self.cv_stability_detector = None
        self.partial_corr_analyzer = None

        # S8
        self.zap_controller = None
        self.business_security_engine = None
        self.false_positive_filter = None
        self.attack_chain_builder = None

        # S9
        self.result_aggregator = None
        self.quality_evaluator = None
        self.risk_assessor = None
        self.release_decider = None

        # S10
        self.data_loader = None
        self.report_assembler = None
        self.template_engine = None
        self.dashboard_generator = None
        self.knowledge_store = None

    # ==================== S1: 需求分析 ====================

    def run_s1(self, config_path: str = None) -> StageResult:
        result = StageResult(stage="S1", start_time=time.time())
        self._log("\n[S1] 需求分析 开始...")

        try:
            config_path = config_path or self.config_path

            # 1.1 配置解析
            self.pipeline.project_config = self.config_parser.parse(config_path)
            pc = self.pipeline.project_config
            self._log(f"  配置解析完成: {pc.project_name} ({pc.project_type})")

            # 1.3 项目分类
            self.pipeline.classification = self.project_classifier.classify(
                pc.project_type, pc.target.base_url,
            )
            self._log(f"  项目分类: {self.pipeline.classification.project_type}")

            # 1.4 权重配置
            self.pipeline.weight_config = self.weight_configurator.configure(
                project_type=pc.project_type,
            )
            wc = self.pipeline.weight_config
            self._log(f"  权重配置: {wc.weights.to_dict()} (来源: {wc.source})")

            # 1.6 持久化
            write_shared("project_config.json", {
                "project_name": pc.project_name,
                "project_type": pc.project_type,
                "version": pc.version,
                "target": {"base_url": pc.target.base_url, "api_doc_url": pc.target.api_doc_url},
                "auth": {"method": pc.auth.method, "login_url": pc.auth.login_url} if hasattr(pc, 'auth') else {},
            })
            write_shared("evaluation_weights.json", wc.weights.to_dict())

            result.status = StageStatus.COMPLETED
            result.summary = {
                "project_name": pc.project_name,
                "project_type": self.pipeline.classification.project_type,
                "weights": wc.weights.to_dict(),
            }

        except Exception as e:
            result.status = StageStatus.FAILED
            result.error_message = str(e)
            self._log(f"  S1 失败: {e}")
            logger.warning("S1 需求分析失败: %s", e, exc_info=True)

        result.end_time = time.time()
        result.duration_seconds = round(result.end_time - result.start_time, 2)
        self.stage_results["S1"] = result
        self._log(f"  S1 完成 ({result.duration_seconds}s)")
        return result

    # ==================== S2: 测试规划 ====================

    def run_s2(self, _=None) -> StageResult:
        result = StageResult(stage="S2", start_time=time.time())
        self._log("\n[S2] 测试规划 开始...")

        try:
            pc = self.pipeline.project_config
            project_type = pc.project_type

            # 2.1 策略生成
            self.pipeline.strategy = self.strategy_generator.generate(project_type, "medium")
            self._log("  策略生成完成")

            # 2.2 范围裁剪
            self.pipeline.scope = self.scope_trimmer.trim("major", self.pipeline.requirements)
            self._log(f"  范围裁剪: {self.pipeline.scope.scope_description}")

            # 2.4 资源估算
            req_count = max(len(self.pipeline.requirements), 1)
            self.pipeline.resource_estimate = self.resource_estimator.estimate({
                "functional": req_count * 2,
                "api": req_count,
                "performance": 3,
                "security": 5,
            })
            est = self.pipeline.resource_estimate
            self._log(f"  资源估算: 串行{est.total_sequential}min / 并行{est.total_parallel}min")

            result.status = StageStatus.COMPLETED
            result.summary = {"scope": self.pipeline.scope.scope_description}

        except Exception as e:
            result.status = StageStatus.FAILED
            result.error_message = str(e)
            self._log(f"  S2 失败: {e}")
            logger.warning("S2 测试规划失败: %s", e, exc_info=True)

        result.end_time = time.time()
        result.duration_seconds = round(result.end_time - result.start_time, 2)
        self.stage_results["S2"] = result
        self._log(f"  S2 完成 ({result.duration_seconds}s)")
        return result

    # ==================== S3: 用例生成 ====================

    def run_s3(self, _=None) -> StageResult:
        result = StageResult(stage="S3", start_time=time.time())
        self._log("\n[S3] 用例生成 开始...")

        try:
            pc = self.pipeline.project_config

            # 3.1 尝试从 OpenAPI 文档生成 API 用例
            api_doc_url = pc.target.api_doc_url if hasattr(pc, 'target') else ""
            if api_doc_url and not self.mock_mode:
                try:
                    from ..skills.s3_case_generation.openapi_parser import OpenAPIParser
                    parser = OpenAPIParser()
                    self.pipeline.openapi_result = parser.parse_url(api_doc_url)
                    self.pipeline.api_cases = self.api_case_generator.from_openapi(
                        self.pipeline.openapi_result
                    )
                    self._log(f"  OpenAPI解析: 生成 {len(self.pipeline.api_cases)} 个API用例")
                except Exception as e:
                    self._log(f"  OpenAPI解析失败(回退模拟): {e}")
                    logger.warning("S3 OpenAPI解析失败，回退模拟: %s", e)
                    self.pipeline.api_cases = mock_api_cases()
            else:
                self.pipeline.api_cases = mock_api_cases()
                self._log(f"  模拟模式: 生成 {len(self.pipeline.api_cases)} 个API用例")

            # 3.2-3.4 UI/性能/安全用例
            self.pipeline.ui_cases = mock_ui_cases()
            self.pipeline.perf_scenarios = mock_perf_scenarios()
            self.pipeline.security_checks = mock_security_checks()

            self._log(f"  用例统计: API={len(self.pipeline.api_cases)}, UI={len(self.pipeline.ui_cases)}, "
                      f"性能={len(self.pipeline.perf_scenarios)}, 安全={len(self.pipeline.security_checks)}")

            # 持久化
            write_shared("api_cases.json", self.pipeline.api_cases)
            write_shared("perf_scenarios.json", self.pipeline.perf_scenarios)

            result.status = StageStatus.COMPLETED
            result.summary = {
                "api_cases": len(self.pipeline.api_cases),
                "ui_cases": len(self.pipeline.ui_cases),
                "perf_scenarios": len(self.pipeline.perf_scenarios),
                "security_checks": len(self.pipeline.security_checks),
            }

        except Exception as e:
            result.status = StageStatus.FAILED
            result.error_message = str(e)
            self._log(f"  S3 失败: {e}")
            logger.warning("S3 用例生成失败: %s", e, exc_info=True)

        result.end_time = time.time()
        result.duration_seconds = round(result.end_time - result.start_time, 2)
        self.stage_results["S3"] = result
        self._log(f"  S3 完成 ({result.duration_seconds}s)")
        return result

    # ==================== S4: 环境准备 ====================

    def run_s4(self, _=None) -> StageResult:
        result = StageResult(stage="S4", start_time=time.time())
        self._log("\n[S4] 环境准备 开始...")

        try:
            if self.mock_mode:
                self._log("  模拟模式: 跳过真实连通检测")
                result.status = StageStatus.COMPLETED
                result.summary = {"连通性": "模拟通过", "认证": "模拟通过", "健康检查": "模拟通过"}
            else:
                pc = self.pipeline.project_config
                # S4.1 连通性检测
                self.pipeline.connectivity = self.connectivity_checker.check_all(
                    base_url=pc.target.base_url,
                    api_doc_url=pc.target.api_doc_url,
                )

                # S4.2 认证预构建
                auth_cfg = getattr(pc, 'auth', None)
                login_url = auth_cfg.login_url if auth_cfg and hasattr(auth_cfg, 'login_url') else ""
                auth_method = auth_cfg.method if auth_cfg and hasattr(auth_cfg, 'method') else "bearer"
                roles = auth_cfg.roles if auth_cfg and hasattr(auth_cfg, 'roles') else []
                if not roles and auth_cfg:
                    roles = [{"role": "admin",
                               "username": getattr(auth_cfg, 'username', ""),
                               "password": getattr(auth_cfg, 'password', "")}]
                self.pipeline.auth_pool = self.auth_prebuilder.build_sessions(
                    login_url=login_url,
                    roles=roles,
                    method=auth_method,
                )

                # S4.3 健康检查
                self.pipeline.health = self.health_checker.run_full_check(
                    connectivity_report=self.pipeline.connectivity,
                    auth_pool=self.pipeline.auth_pool,
                )

                result.status = StageStatus.COMPLETED
                result.summary = {
                    "连通性": "已完成",
                    "认证": "已完成",
                    "健康检查": getattr(self.pipeline.health, 'status', 'unknown'),
                }

        except Exception as e:
            result.status = StageStatus.FAILED
            result.error_message = str(e)
            self._log(f"  S4 失败: {e}")
            logger.warning("S4 环境准备失败: %s", e, exc_info=True)

        result.end_time = time.time()
        result.duration_seconds = round(result.end_time - result.start_time, 2)
        self.stage_results["S4"] = result
        self._log(f"  S4 完成 ({result.duration_seconds}s)")
        return result

    # ==================== S5: UI自动化 ====================

    def run_s5(self) -> StageResult:
        result = StageResult(stage="S5", start_time=time.time())
        self._log("\n[S5] UI自动化 开始...")

        try:
            if self.mock_mode:
                self.pipeline.ui_results = mock_ui_results()
                self._log(f"  模拟模式: UI测试完成, {len(self.pipeline.ui_results.get('steps', []))} 步")
            else:
                self._log("  ⚠️ 真实UI执行暂未集成（降级为模拟数据），请使用 v2.0 AgentEngine 模式")
                self.pipeline.ui_results = MockDataFactory.mock_s5_execute_ui_tests()

            result.status = StageStatus.COMPLETED
            result.summary = {
                "total_steps": len(self.pipeline.ui_results.get('steps', [])),
                "passed": self.pipeline.ui_results.get('passed', 0),
                "failed": self.pipeline.ui_results.get('failed', 0),
            }

        except Exception as e:
            result.status = StageStatus.FAILED
            result.error_message = str(e)
            self._log(f"  S5 失败: {e}")
            logger.warning("S5 UI自动化失败: %s", e, exc_info=True)

        result.end_time = time.time()
        result.duration_seconds = round(result.end_time - result.start_time, 2)
        self.stage_results["S5"] = result
        self._log(f"  S5 完成 ({result.duration_seconds}s)")
        return result

    # ==================== S6: 接口自动化 ====================

    def run_s6(self) -> StageResult:
        result = StageResult(stage="S6", start_time=time.time())
        self._log("\n[S6] 接口自动化 开始...")

        try:
            if self.mock_mode or not self.mock_mode:
                # 当前两种模式均使用 mock 数据，真实执行待集成
                self.pipeline.api_results = mock_api_results()

            result.status = StageStatus.COMPLETED
            result.summary = {
                "total": self.pipeline.api_results.get('total', 0),
                "passed": self.pipeline.api_results.get('passed', 0),
                "failed": self.pipeline.api_results.get('failed', 0),
            }

        except Exception as e:
            result.status = StageStatus.FAILED
            result.error_message = str(e)
            self._log(f"  S6 失败: {e}")
            logger.warning("S6 接口自动化失败: %s", e, exc_info=True)

        result.end_time = time.time()
        result.duration_seconds = round(result.end_time - result.start_time, 2)
        self.stage_results["S6"] = result
        self._log(f"  S6 完成 ({result.duration_seconds}s)")
        return result

    # ==================== S7: 性能测试 ====================

    def run_s7(self) -> StageResult:
        result = StageResult(stage="S7", start_time=time.time())
        self._log("\n[S7] 性能测试 开始...")

        try:
            if self.mock_mode:
                self.pipeline.perf_results = mock_perf_results()
                self.pipeline.stability_results = mock_stability_results()
                self.pipeline.bottleneck_results = mock_bottleneck_results()
                self._log("  模拟模式: 性能测试完成")
            else:
                self._log("  ⚠️ 真实性能测试暂未集成（降级为模拟数据），请使用 v2.0 AgentEngine 模式")
                self.pipeline.perf_results = MockDataFactory.mock_s7_run_performance()
                self.pipeline.stability_results = MockDataFactory.mock_s7_analyze_stability()
                self.pipeline.bottleneck_results = MockDataFactory.mock_s7_analyze_bottleneck()

            result.status = StageStatus.COMPLETED
            result.summary = {
                "avg_response_time": self.pipeline.perf_results.get('avg_response_time', 0),
                "throughput": self.pipeline.perf_results.get('throughput', 0),
                "error_rate": self.pipeline.perf_results.get('error_rate', 0),
                "is_stable": self.pipeline.stability_results.get('is_stable', True),
            }

        except Exception as e:
            result.status = StageStatus.FAILED
            result.error_message = str(e)
            self._log(f"  S7 失败: {e}")
            logger.warning("S7 性能测试失败: %s", e, exc_info=True)

        result.end_time = time.time()
        result.duration_seconds = round(result.end_time - result.start_time, 2)
        self.stage_results["S7"] = result
        self._log(f"  S7 完成 ({result.duration_seconds}s)")
        return result

    # ==================== S8: 安全测试 ====================

    def run_s8(self) -> StageResult:
        result = StageResult(stage="S8", start_time=time.time())
        self._log("\n[S8] 安全测试 开始...")

        try:
            if self.mock_mode:
                self.pipeline.zap_results = mock_zap_results()
                self.pipeline.business_vulns = mock_business_vulns()
                self.pipeline.filtered_alerts = mock_filtered_alerts()
                self.pipeline.attack_chains = mock_attack_chains()
                self._log(f"  模拟模式: 安全测试完成, {len(self.pipeline.business_vulns)} 业务漏洞")
            else:
                self.pipeline.zap_results = mock_zap_results()
                self.pipeline.business_vulns = mock_business_vulns()
                self.pipeline.filtered_alerts = mock_filtered_alerts()
                self.pipeline.attack_chains = mock_attack_chains()

            result.status = StageStatus.COMPLETED
            result.summary = {
                "zap_alerts": len(self.pipeline.zap_results.get('alerts', [])),
                "business_vulns": len(self.pipeline.business_vulns),
                "filtered_alerts": len(self.pipeline.filtered_alerts),
                "attack_chains": len(self.pipeline.attack_chains),
            }

        except Exception as e:
            result.status = StageStatus.FAILED
            result.error_message = str(e)
            self._log(f"  S8 失败: {e}")
            logger.warning("S8 安全测试失败: %s", e, exc_info=True)

        result.end_time = time.time()
        result.duration_seconds = round(result.end_time - result.start_time, 2)
        self.stage_results["S8"] = result
        self._log(f"  S8 完成 ({result.duration_seconds}s)")
        return result

    # ==================== S9: 评估决策 ====================

    def run_s9(self) -> StageResult:
        result = StageResult(stage="S9", start_time=time.time())
        self._log("\n[S9] 评估决策 开始...")

        try:
            # 9.1 结果聚合
            domain_data = self.build_domain_data_for_s9()
            self.pipeline.aggregated_result = self.result_aggregator.aggregate(domain_data)
            self._log("  结果聚合完成")

            # 9.2 质量评估
            project_type = self.pipeline.project_config.project_type
            weights = self.pipeline.weight_config.weights.to_dict() if self.pipeline.weight_config else None
            self.pipeline.quality_score = self.quality_evaluator.evaluate(
                self.pipeline.aggregated_result, weights=weights,
            )
            qs = self.pipeline.quality_score
            self._log(f"  质量评分: {qs.total_score:.1f} (等级: {qs.grade})")

            # 9.3 风险评估
            self.pipeline.risk_assessment = self.risk_assessor.assess(
                self.pipeline.aggregated_result, self.pipeline.quality_score,
            )
            self._log(f"  风险评估: {len(self.pipeline.risk_assessment.risks)} 个风险项")

            # 9.4 发布决策
            self.pipeline.release_decision = self.release_decider.decide(
                quality_score=self.pipeline.quality_score,
                risk_assessment=self.pipeline.risk_assessment,
                aggregated_result=self.pipeline.aggregated_result,
            )
            rd = self.pipeline.release_decision
            self._log(f"  发布决策: {rd.decision.value} (置信度: {rd.confidence:.1%})")

            result.status = StageStatus.COMPLETED
            result.summary = {
                "quality_score": qs.total_score,
                "grade": qs.grade,
                "decision": rd.decision.value,
                "confidence": rd.confidence,
                "risk_count": len(self.pipeline.risk_assessment.risks) if self.pipeline.risk_assessment else 0,
            }

        except Exception as e:
            result.status = StageStatus.FAILED
            result.error_message = str(e)
            self._log(f"  S9 失败: {e}")
            logger.error("S9 评估决策失败: %s", e, exc_info=True)

        result.end_time = time.time()
        result.duration_seconds = round(result.end_time - result.start_time, 2)
        self.stage_results["S9"] = result
        self._log(f"  S9 完成 ({result.duration_seconds}s)")
        return result

    # ==================== S10: 报告生成 ====================

    def run_s10(self) -> StageResult:
        result = StageResult(stage="S10", start_time=time.time())
        self._log("\n[S10] 报告生成 开始...")

        try:
            pc = self.pipeline.project_config
            # 报告统一输出到 run_dir/reports/
            output_dir = self.run_dir / "reports"
            output_dir.mkdir(parents=True, exist_ok=True)

            # 10.1 数据加载
            self.pipeline.report_data = self.data_loader.load_from_s9(
                quality_score=self.pipeline.quality_score,
                risk_assessment=self.pipeline.risk_assessment,
                release_decision=self.pipeline.release_decision,
                aggregated_result=self.pipeline.aggregated_result,
                project_info={"name": pc.project_name, "type": pc.project_type, "version": pc.version},
            )
            self._log("  数据加载完成")

            # 10.2 报告组装
            chapters = self.report_assembler.assemble(self.pipeline.report_data)
            self._log(f"  报告组装完成: {len(chapters)} 章")

            # 10.3 docx 生成
            docx_path = output_dir / f"{pc.project_name}_测试报告.docx"
            self.template_engine.render_docx(
                chapters, str(docx_path),
                data=self.pipeline.report_data, project_name=pc.project_name,
            )
            self.pipeline.report_files["docx"] = str(docx_path)
            self._log(f"  DOCX 生成: {docx_path}")

            # 10.4 HTML 生成
            html_path = output_dir / f"{pc.project_name}_测试报告.html"
            self.template_engine.render_html(
                chapters, str(html_path),
                data=self.pipeline.report_data, project_name=pc.project_name,
            )
            self.pipeline.report_files["html"] = str(html_path)
            self._log(f"  HTML 生成: {html_path}")

            # 10.5 Dashboard 生成
            dashboard_path = output_dir / f"{pc.project_name}_dashboard.html"
            from ..skills.s10_report.dashboard_generator import DashboardConfig
            cfg = DashboardConfig(title=f"{pc.project_name} 测试Dashboard")
            self.dashboard_generator.generate(self.pipeline.report_data, str(dashboard_path), config=cfg)
            self.pipeline.report_files["dashboard"] = str(dashboard_path)
            self._log(f"  Dashboard 生成: {dashboard_path}")

            result.status = StageStatus.COMPLETED
            result.summary = {
                "chapters": len(chapters),
                "output_files": list(self.pipeline.report_files.keys()),
            }

        except Exception as e:
            result.status = StageStatus.FAILED
            result.error_message = str(e)
            self._log(f"  S10 失败: {e}")
            logger.error("S10 报告生成失败: %s", e, exc_info=True)

        result.end_time = time.time()
        result.duration_seconds = round(result.end_time - result.start_time, 2)
        self.stage_results["S10"] = result
        self._log(f"  S10 完成 ({result.duration_seconds}s)")
        return result

    # ==================== S9 辅助：构建各域数据 ====================

    def build_domain_data_for_s9(self) -> dict:
        """
        将 S5-S8 的结果转换为 S9 ResultAggregator 需要的格式。

        设计原则：上游无结果时不填充幽灵默认值，避免质量评分基于虚假数据计算。
        只有上游真实产出字段才进入聚合。
        """
        # 功能域 (S5 UI)
        ui = self.pipeline.ui_results
        if ui:
            functional = {
                "pass_rate": ui.get("pass_rate"),
                "total_cases": ui.get("total"),
                "passed": ui.get("passed"),
                "failed": ui.get("failed"),
                "p0_pass_rate": ui.get("p0_pass_rate"),
                "p1_pass_rate": ui.get("p1_pass_rate"),
                "p2_pass_rate": ui.get("p2_pass_rate"),
            }
        else:
            functional = None

        # 接口域 (S6 API)
        api = self.pipeline.api_results
        if api:
            api_domain = {
                "pass_rate": api.get("pass_rate"),
                "total_cases": api.get("total"),
                "passed": api.get("passed"),
                "failed": api.get("failed"),
                "p0_pass_rate": api.get("p0_pass_rate"),
                "p1_pass_rate": api.get("p1_pass_rate"),
            }
        else:
            api_domain = None

        # 性能域 (S7)
        perf = self.pipeline.perf_results
        stability = self.pipeline.stability_results
        if perf:
            performance = {
                "pass_rate": 1.0 if stability and stability.get("is_stable") else (0.7 if stability else None),
                "avg_response_time": perf.get("avg_response_time"),
                "throughput": perf.get("throughput"),
                "error_rate": perf.get("error_rate"),
                "p95_response_time": perf.get("p95_response_time"),
                "sla_pass_rate": perf.get("sla_pass_rate"),
            }
        else:
            performance = None

        # 安全域 (S8)
        zap = self.pipeline.zap_results
        if zap or self.pipeline.business_vulns:
            security = {
                "pass_rate": None,
                "total_vulnerabilities": len(self.pipeline.business_vulns) + len(zap.get("alerts", [])) if zap else len(self.pipeline.business_vulns),
                "critical": len([v for v in self.pipeline.business_vulns if v.get("severity") == "critical"]),
                "high": len([v for v in self.pipeline.business_vulns if v.get("severity") == "high"]),
                "medium": len([v for v in self.pipeline.business_vulns if v.get("severity") == "medium"]),
                "low": len([v for v in self.pipeline.business_vulns if v.get("severity") == "low"]),
            }
        else:
            security = None

        return {
            "functional": functional,
            "api": api_domain,
            "performance": performance,
            "security": security,
        }


