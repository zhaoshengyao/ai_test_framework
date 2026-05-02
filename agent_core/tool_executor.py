"""
工具执行器（Tool Executor）
=======================
封装工具调用、依赖注入、重试逻辑、失败处理和并行执行。

从 engine.py 拆分出来，使主引擎文件更简洁。
"""

import json
import concurrent.futures
from typing import Optional, List, Tuple, Dict, Callable
from .context import AgentContext
from .tools.base import BaseTool, ToolResult
from .tools.registry import ToolRegistry
from .tools.dependency import ToolDependencyManager
from .tools.mock_data import MockDataFactory, ExceptionSimulator
from .config import STAGE_TOOL_MAP


class ToolExecutor:
    """工具执行器：负责工具调用、重试、并行执行和失败处理"""

    def __init__(
        self,
        registry: ToolRegistry,
        dep_manager: ToolDependencyManager,
        config: object,  # AgentConfig
        ctx_provider: Callable[[], AgentContext],  # 延迟获取 ctx
        log_fn: Callable[[str], None],  # 日志回调
        get_stage_tools_fn: Callable[[str], set],  # _get_stage_tools_static
        update_working_data_fn: Callable[[str, ToolResult, AgentContext], None],
    ):
        self.registry = registry
        self.dep_manager = dep_manager
        self.config = config
        self._get_ctx = ctx_provider
        self._log = log_fn
        self._get_stage_tools = get_stage_tools_fn
        self._update_working_data = update_working_data_fn

    # ─────────────────────────────────────────
    # 依赖注入 + 执行
    # ─────────────────────────────────────────

    def execute_with_context(
        self, tool_name: str, arguments: dict
    ) -> ToolResult:
        """带依赖注入的工具执行，返回 ToolResult"""
        ctx = self._get_ctx()

        # 1. 依赖注入：从 WorkingData 自动填充参数
        merged_args, dep_errors = self.dep_manager.inject(
            tool_name, arguments, ctx.working_data,
        )

        if dep_errors:
            ready, missing = self.dep_manager.check_readiness(
                tool_name, ctx.working_data,
            )
            if not ready:
                missing_str = ", ".join(missing)
                self._log(f"   [WARN] 依赖未就绪: {missing_str}")

                suggestions = self._suggest_prerequisite_tools(missing)
                if suggestions:
                    self._log(f"   [TIP] 建议先执行: {', '.join(suggestions)}")

                return ToolResult(
                    success=False,
                    error=f"依赖未就绪: {missing_str}。请先执行: {', '.join(suggestions)}"
                )

            # 非必需依赖缺失 → 用空参数继续
            for err in dep_errors:
                self._log(f"   [WARN] {err}")

        # 2. 带重试执行
        return self.execute_with_retry(tool_name, merged_args)

    # ─────────────────────────────────────────
    # 重试执行
    # ─────────────────────────────────────────

    def execute_with_retry(
        self, tool_name: str, arguments: dict
    ) -> ToolResult:
        """带重试的工具执行，返回 ToolResult

        重要：参数校验失败（validate_params 返回错误）是确定性错误，
        不会因重试而成功。直接返回，不浪费重试次数。
        """
        ctx = self._get_ctx()
        max_retries = self.config.retry_on_error

        # 先做一次预校验：如果是参数类错误，直接返回不重试
        tool = self.registry.get(tool_name)
        if tool and not ctx.working_data.mock_mode:
            pre_err = tool.validate_params(**arguments)
            if pre_err:
                return ToolResult(success=False, error=f"参数校验失败: {pre_err}")

        for attempt in range(max_retries + 1):
            # mock 模式：优先使用 mock 数据
            if ctx.working_data.mock_mode:
                safe_args = {k: v for k, v in arguments.items() if k != "tool_name"}
                mock_data = MockDataFactory.get_mock_data(tool_name, **safe_args)
                if mock_data is not None:
                    # 异常模拟
                    exception_sim = getattr(self, '_exception_sim', None)
                    if exception_sim and exception_sim.should_simulate_failure(tool_name):
                        error_msg = exception_sim.get_simulated_error(tool_name)
                        result = ToolResult(success=False, error=error_msg)
                    else:
                        result = ToolResult(
                            success=True,
                            data=mock_data,
                            summary=f"[OK] [{tool_name}] mock 数据生成完成",
                        )

                    if result.success:
                        self._update_working_data(tool_name, result, ctx)
                        return result

                    if attempt < max_retries:
                        self._log(f"   重试 {attempt + 1}/{max_retries}: {result.error}")
                        continue
                    else:
                        ctx.errors.append(f"{tool_name}: {result.error}")
                        return result

            # 真实模式：调用工具
            result = self.registry.execute(tool_name, **arguments)

            if result.success:
                self._update_working_data(tool_name, result, ctx)
                return result

            # 参数类错误是确定性的，不重试
            param_err_keywords = [
                "未知参数", "unknown parameter", "missing parameter",
                "缺少必需参数", "参数校验失败",
            ]
            if any(kw in (result.error or "") for kw in param_err_keywords):
                ctx.errors.append(f"{tool_name}: {result.error}")
                return result

            if attempt < max_retries:
                self._log(f"   重试 {attempt + 1}/{max_retries}: {result.error}")
                continue
            else:
                ctx.errors.append(f"{tool_name}: {result.error}")
                return result

        return ToolResult(success=False, error="重试次数耗尽")

    # ─────────────────────────────────────────
    # 并行执行
    # ─────────────────────────────────────────

    def execute_tools_parallel(
        self, tool_calls: list, ctx: AgentContext
    ) -> list:
        """
        并行执行多个工具（用于 S5-S8 阶段）
        使用 ThreadPoolExecutor 并行执行，保持返回顺序与 tool_calls 一致

        线程安全：
        - 并行执行时只执行工具，不更新 working_data
        - 返回结果后，由调用方顺序更新 working_data
        """
        def _execute_one(tc):
            """执行单个工具调用（不更新 working_data，保证线程安全）"""
            try:
                tool = self.registry.get(tc.name)
                if tool is None:
                    return tc, ToolResult(success=False, error=f"工具 {tc.name} 未找到")

                # 依赖注入
                merged_args, dep_errors = self.dep_manager.inject(
                    tc.name, tc.arguments, ctx.working_data
                )
                if dep_errors:
                    return tc, ToolResult(success=False, error=f"依赖错误: {', '.join(dep_errors)}")

                # 执行工具（不更新 working_data）
                result = self.registry.execute(tc.name, **merged_args)
                return tc, result
            except Exception as e:
                return tc, ToolResult(success=False, error=str(e))

        results = []
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as executor:
            future_to_tc = {
                executor.submit(_execute_one, tc): tc
                for tc in tool_calls
            }

            for future in concurrent.futures.as_completed(future_to_tc):
                tc = future_to_tc[future]
                try:
                    _, result = future.result()
                    results.append((tc, result))
                except Exception as e:
                    tc = future_to_tc[future]
                    results.append((tc, ToolResult(success=False, error=str(e))))

        # 按 tool_calls 原始顺序排序
        tc_order = {id(tc): i for i, tc in enumerate(tool_calls)}
        results.sort(key=lambda x: tc_order[id(x[0])])

        self._log(f"⚡ 并行执行完成，返回 {len(results)} 个结果")
        return results

    # ─────────────────────────────────────────
    # 失败处理（P0 快速失败机制）
    # ─────────────────────────────────────────

    def handle_tool_failure(
        self,
        tool_name: str,
        result: ToolResult,
        observation: str,
        available_tools: list,
        current_stage: str,
        *,
        consecutive_failures: int,
        tool_fail_streak: dict,
        error_type_streak: dict,
        skipped_tools: set,
        ctx: AgentContext,
    ) -> Tuple[str, int]:
        """
        P0 快速失败机制

        Returns:
            (observation, consecutive_failures)
        """
        consecutive_failures += 1

        # P0-1: 同工具连续失败计数
        tool_fail_streak[tool_name] = tool_fail_streak.get(tool_name, 0) + 1

        # P0-2: 参数校验失败 → 自动注入正确 schema 提示
        is_param_error = (
            any(kw in (result.error or "") for kw in [
                "未知参数", "unknown parameter", "missing parameter",
                "缺少参数", "参数错误", "invalid parameter", "extra inputs",
                "参数校验失败", "缺少必需参数",
            ])
        )
        if is_param_error:
            tool_schema = next(
                (t for t in available_tools if t['function']['name'] == tool_name), None
            )
            if tool_schema:
                params_desc = json.dumps(
                    tool_schema['function'].get('parameters', {}),
                    ensure_ascii=False, indent=2
                )
                observation += (
                    f"\n\n[SCHEMA提示] {tool_name} 的正确参数定义如下，请严格按照此schema传参：\n"
                    f"```json\n{params_desc}\n```"
                )
                self._log(f"   [自纠] 已注入 {tool_name} 正确参数 schema")

        # 提取错误类型指纹
        err_fingerprint = (result.error or observation)[:60].strip()
        error_type_streak[err_fingerprint] = error_type_streak.get(err_fingerprint, 0) + 1

        # P0-1: 同工具连续失败 ≥2 次 → 标记跳过
        if tool_fail_streak.get(tool_name, 0) >= 2:
            skipped_tools.add(tool_name)
            self._log(f"⚠️ 工具 {tool_name} 连续失败2次，标记为跳过")
            ctx.errors.append(f"工具 {tool_name} 连续失败被跳过")

        # P0-1: 同类错误连续出现 ≥3 次 → 跳过当前阶段
        if error_type_streak.get(err_fingerprint, 0) >= 3:
            self._log(f"⚠️ 同类错误连续出现3次（{err_fingerprint[:40]}...），跳过当前阶段")
            ctx.errors.append(f"同类错误连续3次，已跳过：{err_fingerprint[:40]}")
            stage_tools = self._get_stage_tools(current_stage)
            skipped_tools.update(stage_tools)
            error_type_streak.clear()

        return observation, consecutive_failures

    # ─────────────────────────────────────────
    # 前置工具建议
    # ─────────────────────────────────────────

    def _suggest_prerequisite_tools(self, missing_fields: List[str]) -> List[str]:
        """根据缺失字段推荐需要先执行的工具"""
        field_to_tool = {
            "project_config": "s1_parse_config",
            "requirements": "s1_extract_requirements",
            "classification": "s1_classify_project",
            "weight_config": "s1_configure_weights",
            "change_analysis": "s1_analyze_changes",
            "strategy": "s2_generate_strategy",
            "scope": "s2_trim_scope",
            "resource_estimate": "s2_estimate_resources",
            "openapi_result": "s3_parse_openapi",
            "api_cases": "s3_generate_api_cases",
            "ui_cases": "s3_generate_ui_cases",
            "perf_scenarios": "s3_generate_perf_cases",
            "security_cases": "s3_generate_security_cases",
            "connectivity": "s4_check_connectivity",
            "auth_pool": "s4_prebuild_auth",
            "health": "s4_check_health",
            "ui_results": "s5_execute_ui_tests",
            "api_results": "s6_execute_api_tests",
            "perf_results": "s7_run_performance",
            "stability_results": "s7_analyze_stability",
            "bottleneck_results": "s7_analyze_bottleneck",
            "zap_results": "s8_run_security_scan",
            "business_vulns": "s8_detect_business_vulns",
            "filtered_alerts": "s8_filter_false_positives",
            "attack_chains": "s8_build_attack_chains",
            "aggregated_result": "s9_aggregate_results",
            "quality_score": "s9_evaluate_quality",
            "risk_assessment": "s9_assess_risk",
            "release_decision": "s9_decide_release",
            "report_data": "s10_assemble_report",
            "report_files": "s10_generate_docx",
        }
        return list(dict.fromkeys(
            field_to_tool.get(f) for f in missing_fields if f in field_to_tool
        ))
