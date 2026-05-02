"""
Prompt 策略引擎
================
根据当前阶段和执行状态，动态选择最优 Prompt 策略

核心能力：
1. 阶段感知 —— 不同阶段使用不同的推理引导
2. Few-Shot 示例 —— 为 LLM 提供典型操作范例
3. 自适应模板 —— 根据执行进展动态调整 Prompt 内容
4. 上下文压缩 —— 避免对话历史过长导致 token 浪费
"""

import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Optional


class PromptStrategy(str, Enum):
    """Prompt 策略类型"""
    STANDARD = "standard"           # 标准模式：通用 ReAct
    STAGE_AWARE = "stage_aware"     # 阶段感知：根据当前阶段注入特定引导
    ERROR_RECOVERY = "error_recovery"  # 错误恢复：引导 LLM 从错误中恢复
    FAST_TRACK = "fast_track"       # 快速通道：跳过可选步骤，直奔目标
    EXPLORATION = "exploration"     # 探索模式：不确定时引导 LLM 探索


@dataclass
class StageProfile:
    """阶段画像——描述每个阶段的特点"""
    name: str
    description: str
    key_tools: list[str]
    required_inputs: list[str]       # 必需的输入字段
    expected_outputs: list[str]      # 预期输出字段
    common_errors: list[str]         # 常见错误
    tips: list[str]                  # 阶段提示
    can_skip: bool = False           # 是否可跳过
    parallel_group: str = ""         # 并行组（同组可并行执行）


# ==================== 阶段画像定义 ====================

STAGE_PROFILES: dict[str, StageProfile] = {
    "S1": StageProfile(
        name="需求分析",
        description="解析项目配置、提取需求、分类项目、配置权重、变更分析",
        key_tools=["s1_parse_config", "s1_extract_requirements", "s1_classify_project",
                    "s1_configure_weights", "s1_analyze_changes"],
        required_inputs=["config_path"],
        expected_outputs=["project_config", "requirements", "classification", "weight_config"],
        common_errors=["配置文件格式错误", "API文档解析失败", "项目类型识别异常"],
        tips=["首先解析配置，确认项目基本信息", "提取需求时注意区分功能性和非功能性需求",
              "项目类型影响后续权重配置和策略选择"],
    ),
    "S2": StageProfile(
        name="测试规划",
        description="生成测试策略、裁剪测试范围、估算资源",
        key_tools=["s2_generate_strategy", "s2_trim_scope", "s2_estimate_resources"],
        required_inputs=["classification", "weight_config"],
        expected_outputs=["strategy", "scope", "resource_estimate"],
        common_errors=["策略与项目类型不匹配", "范围裁剪过度导致覆盖不足"],
        tips=["策略应与项目类型匹配（金融→focused，内部→sequential）",
              "范围裁剪要考虑时间约束和风险偏好"],
    ),
    "S3": StageProfile(
        name="用例生成",
        description="生成接口/UI/性能/安全测试用例",
        key_tools=["s3_generate_api_cases", "s3_generate_ui_cases",
                    "s3_generate_perf_cases", "s3_generate_security_cases"],
        required_inputs=["strategy", "scope"],
        expected_outputs=["api_cases", "ui_cases", "perf_scenarios", "security_checks"],
        common_errors=["OpenAPI文档格式不支持", "CRUD链路推断失败", "用例覆盖率不足"],
        tips=["接口用例优先级最高，通常必选", "UI用例根据项目是否有Web界面决定",
              "性能和安全用例根据项目类型和策略决定"],
    ),
    "S4": StageProfile(
        name="环境准备",
        description="连通性检测、认证预构建、健康检查",
        key_tools=["s4_check_connectivity", "s4_prebuild_auth", "s4_check_health"],
        required_inputs=["api_cases", "base_url"],
        expected_outputs=["connectivity", "auth_pool", "health"],
        common_errors=["目标服务不可达", "认证信息过期", "健康检查超时"],
        tips=["连通性检测是执行前提，失败需优先处理", "认证预构建能大幅减少后续测试的认证开销",
              "健康检查失败可能意味着环境问题，需要决策是否继续"],
        can_skip=False,
    ),
    "S5": StageProfile(
        name="UI自动化测试",
        description="Playwright驱动的UI自动化执行",
        key_tools=["s5_execute_ui_tests"],
        required_inputs=["ui_cases", "base_url", "connectivity"],
        expected_outputs=["ui_results"],
        common_errors=["元素定位失败", "页面加载超时", "Vue3运行时提取异常"],
        tips=["四层自愈机制会自动处理大部分定位问题",
              "如果大面积定位失败，检查页面是否有重大改版"],
        can_skip=True,
        parallel_group="execution",
    ),
    "S6": StageProfile(
        name="接口自动化测试",
        description="基于依赖图的接口自动化执行",
        key_tools=["s6_execute_api_tests"],
        required_inputs=["api_cases", "auth_pool"],
        expected_outputs=["api_results"],
        common_errors=["接口返回异常", "认证失效", "依赖接口超时"],
        tips=["依赖图确保接口按正确顺序执行", "批量执行时注意限流"],
        can_skip=False,
        parallel_group="execution",
    ),
    "S7": StageProfile(
        name="性能测试",
        description="JMeter驱动的性能测试+CV稳态+偏相关瓶颈分析",
        key_tools=["s7_run_performance", "s7_analyze_stability", "s7_analyze_bottleneck"],
        required_inputs=["perf_scenarios", "api_cases"],
        expected_outputs=["perf_results", "stability_results", "bottleneck_results"],
        common_errors=["JMeter未安装或路径错误", "性能指标异常波动", "偏相关矩阵奇异"],
        tips=["CV稳态检测会自动切分预热和稳态阶段",
              "偏相关瓶颈分析能识别虚假相关性，VIF>10表示共线性严重"],
        can_skip=True,
        parallel_group="execution",
    ),
    "S8": StageProfile(
        name="安全测试",
        description="ZAP扫描+业务安全检测+误报过滤+攻击链构建",
        key_tools=["s8_run_security_scan", "s8_detect_business_vulns",
                    "s8_filter_false_positives", "s8_build_attack_chains"],
        required_inputs=["api_list", "auth_pool"],
        expected_outputs=["zap_results", "business_vulns", "filtered_alerts", "attack_chains"],
        common_errors=["ZAP服务未启动", "业务越权检测缺少多角色凭据", "攻击链构建缺少前置漏洞"],
        tips=["ZAP扫描和业务安全检测互补", "三级误报过滤确保高置信度",
              "攻击链自动发现能揭示单漏洞无法发现的组合风险"],
        can_skip=True,
        parallel_group="execution",
    ),
    "S9": StageProfile(
        name="评估决策",
        description="结果聚合+四维加权评估+5×5风险矩阵+9规则发布决策",
        key_tools=["s9_aggregate_results", "s9_evaluate_quality",
                    "s9_assess_risk", "s9_decide_release"],
        required_inputs=["ui_results", "api_results", "perf_results", "zap_results"],
        expected_outputs=["aggregated_result", "quality_score", "risk_assessment", "release_decision"],
        common_errors=["各域结果格式不一致", "权重配置缺失", "风险矩阵输入不足"],
        tips=["聚合器会自动规范化各域数据格式", "安全漏洞扣分是硬性规则",
              "发布决策有三个风险偏好档位可选"],
    ),
    "S10": StageProfile(
        name="报告生成",
        description="12章报告组装+docx/html/dashboard+知识库",
        key_tools=["s10_assemble_report", "s10_generate_docx",
                    "s10_generate_html", "s10_generate_dashboard"],
        required_inputs=["aggregated_result", "quality_score", "risk_assessment", "release_decision"],
        expected_outputs=["report_data", "report_files"],
        common_errors=["模板渲染失败", "ECharts配置错误", "知识库写入权限不足"],
        tips=["报告章节组装后会自动生成三种格式", "Dashboard使用ECharts暗色主题",
              "知识库支持全文搜索和组合检索"],
    ),
}


# ==================== Few-Shot 示例库 ====================

FEW_SHOT_EXAMPLES: dict[str, list[dict]] = {
    "s1_parse_config": [
        {
            "situation": "首次执行，需要解析项目配置",
            "thought": "当前任务刚启动，需要先解析配置文件获取项目基本信息",
            "action": "s1_parse_config",
            "arguments": {"config_path": "config.yaml"},
            "observation": "✅ 配置解析完成: 项目类型=internal, base_url=http://localhost:8080",
        },
    ],
    "s1_classify_project": [
        {
            "situation": "配置已解析，需要确定项目类型",
            "thought": "配置已获取，需要根据项目特征确定类型，这会影响后续权重配置和测试策略",
            "action": "s1_classify_project",
            "arguments": {"project_type": "internal", "base_url": "http://localhost:8080"},
            "observation": "✅ 项目分类完成: 类型=internal, 建议权重=功能55%+接口25%+性能10%+安全10%",
        },
    ],
    "s3_generate_api_cases": [
        {
            "situation": "策略已生成，需要生成接口测试用例",
            "thought": "测试策略已确定，接口测试是核心，需要从OpenAPI文档自动生成CRUD链路用例",
            "action": "s3_generate_api_cases",
            "arguments": {"spec_source": "openapi", "spec_path": "api.yaml"},
            "observation": "✅ 生成12个接口测试用例: CRUD链路3条 + 独立接口9个",
        },
    ],
    "s4_check_connectivity": [
        {
            "situation": "用例已生成，执行前需要检查环境",
            "thought": "测试用例已就绪，但在执行前必须确认目标服务可达，避免无效执行",
            "action": "s4_check_connectivity",
            "arguments": {"base_url": "http://localhost:8080", "endpoints": ["/api/health", "/api/v1"]},
            "observation": "✅ 连通性检测通过: 2/2端点可达, 延迟<100ms",
        },
        {
            "situation": "连通性检测失败",
            "thought": "目标服务不可达，可能是环境未启动或网络问题，需要评估是否继续",
            "action": "s4_check_connectivity",
            "arguments": {"base_url": "http://localhost:8080", "endpoints": ["/api/health"]},
            "observation": "❌ 连通性检测失败: 所有端点不可达。建议: 1)确认服务是否启动 2)检查网络配置",
        },
    ],
    "s5_execute_ui_tests": [
        {
            "situation": "UI用例已生成，环境已就绪",
            "thought": "环境检测通过，可以开始UI自动化测试。Playwright会使用四层自愈策略处理定位问题",
            "action": "s5_execute_ui_tests",
            "arguments": {"ui_cases": "...", "base_url": "http://localhost:8080", "browser": "chromium"},
            "observation": "✅ UI测试完成: 20/22通过, 2个需要自愈修复, 最终通过率100%",
        },
    ],
    "s7_run_performance": [
        {
            "situation": "接口测试完成，需要性能测试",
            "thought": "接口测试已通过，根据策略需要运行性能测试。JMeter会自动生成JMX并执行",
            "action": "s7_run_performance",
            "arguments": {"perf_scenarios": "...", "jmeter_path": "D:/jmeter/jmeter/bin"},
            "observation": "✅ 性能测试完成: 平均响应时间120ms, P99=450ms, 吞吐量500/s, 错误率0.1%",
        },
    ],
    "s9_decide_release": [
        {
            "situation": "所有测试完成，需要发布决策",
            "thought": "所有测试阶段已完成，质量评分和风险评估均有结果，可以做出发布决策",
            "action": "s9_decide_release",
            "arguments": {"quality_score": 85, "risk_level": "medium", "risk_preference": "moderate"},
            "observation": "✅ 发布决策: 有条件发布。质量评分85分(≥80), 中等风险需关注2项安全漏洞",
        },
    ],
    "error_recovery": [
        {
            "situation": "连通性检测失败",
            "thought": "目标服务不可达，可能原因: 1)服务未启动 2)网络问题 3)URL配置错误。先重试一次连通性检测，若仍失败则跳过当前阶段",
            "action": "s4_check_connectivity",
            "arguments": {"base_url": "http://localhost:8080", "endpoints": ["/api/health"]},
            "observation": "❌ 连通性重试仍失败。策略: 跳过S4环境准备，在报告中标注环境异常",
        },
        {
            "situation": "安全扫描发现大量漏洞",
            "thought": "ZAP扫描发现15个告警，其中3个高风险。需要先进行误报过滤再评估影响",
            "action": "s8_filter_false_positives",
            "arguments": {"raw_alerts": "..."},
            "observation": "✅ 误报过滤完成: 15个告警→6个真实漏洞(3高+2中+1低), 置信度>0.8",
        },
    ],
}


# ==================== 自适应 Prompt 模板 ====================

STAGE_AWARE_TEMPLATES: dict[str, str] = {
    "S1": """## 当前阶段: S1 需求分析
这是测试流程的起点，核心目标是获取项目配置和需求信息。

**关键步骤**:
1. 首先调用 `s1_parse_config` 解析配置文件
2. 根据配置提取需求 (`s1_extract_requirements`)
3. 确定项目类型 (`s1_classify_project`) —— 这决定了后续权重和策略
4. 配置评估权重 (`s1_configure_weights`)
5. 如有历史版本，进行变更分析 (`s1_analyze_changes`)

**注意**: S1的结果会影响整个测试链路，务必确保配置信息准确完整。""",

    "S2": """## 当前阶段: S2 测试规划
基于S1的需求和分类，制定测试策略和范围。

**关键步骤**:
1. 根据项目类型生成测试策略 (`s2_generate_strategy`)
2. 根据变更类型裁剪测试范围 (`s2_trim_scope`)
3. 估算所需资源 (`s2_estimate_resources`)

**策略选择指南**:
- internal项目: 功能+接口为主，性能和安全可选
- external项目: 全覆盖，安全测试必选
- saas项目: 性能测试权重加大
- financial项目: 安全测试权重最高""",

    "S3": """## 当前阶段: S3 用例生成
根据测试策略生成各类测试用例。

**关键步骤**:
1. 接口用例优先 (`s3_generate_api_cases`) —— 支持OpenAPI/Swagger自动解析
2. UI用例 (`s3_generate_ui_cases`) —— 仅Web项目需要
3. 性能场景 (`s3_generate_perf_cases`) —— 根据策略决定
4. 安全用例 (`s3_generate_security_cases`) —— 根据策略决定

**智能特性**:
- OpenAPI解析器自动推断CRUD语义和参数依赖
- 自动生成CRUD链路用例（创建→读取→更新→删除）""",

    "S4": """## 当前阶段: S4 环境准备
执行前的环境验证和认证准备。

**关键步骤**:
1. 连通性检测 (`s4_check_connectivity`) —— 必须通过才能继续
2. 认证预构建 (`s4_prebuild_auth`) —— 减少后续测试认证开销
3. 健康检查 (`s4_check_health`) —— 评估环境稳定性

**重要**: 连通性失败时不建议继续执行，除非用户确认可跳过。""",

    "S5": """## 当前阶段: S5 UI自动化测试
Playwright驱动的UI测试执行。

**关键步骤**:
1. 执行UI测试 (`s5_execute_ui_tests`)

**特性**: 四层自愈定位（CSS→XPath→文本→Vue3运行时），大部分定位问题可自动修复。""",

    "S6": """## 当前阶段: S6 接口自动化测试
基于依赖图的接口测试执行。

**关键步骤**:
1. 执行接口测试 (`s6_execute_api_tests`)

**特性**: 依赖图自动排序接口执行顺序，确保前置接口先执行。""",

    "S7": """## 当前阶段: S7 性能测试
JMeter性能测试+CV稳态+偏相关瓶颈分析。

**关键步骤**:
1. 运行性能测试 (`s7_run_performance`)
2. 稳态分析 (`s7_analyze_stability`) —— CV变异系数检测
3. 瓶颈分析 (`s7_analyze_bottleneck`) —— 偏相关+VIF共线性

**专利特性**: CV双因子稳态检测和偏相关瓶颈定位是系统专利点。""",

    "S8": """## 当前阶段: S8 安全测试
ZAP扫描+业务安全检测+误报过滤+攻击链。

**关键步骤**:
1. ZAP安全扫描 (`s8_run_security_scan`)
2. 业务安全检测 (`s8_detect_business_vulns`) —— IDOR/价格篡改/ID枚举等
3. 误报过滤 (`s8_filter_false_positives`) —— 三级过滤确保高置信度
4. 攻击链构建 (`s8_build_attack_chains`) —— 发现组合风险

**专利特性**: 业务语义越权发现和攻击链自动发现是系统专利点。""",

    "S9": """## 当前阶段: S9 评估决策
综合评估测试结果，给出质量评分、风险等级和发布决策。

**关键步骤**:
1. 聚合结果 (`s9_aggregate_results`)
2. 质量评估 (`s9_evaluate_quality`) —— 四维加权
3. 风险评估 (`s9_assess_risk`) —— 5×5矩阵
4. 发布决策 (`s9_decide_release`) —— 9规则决策

**评估维度**: 功能(UI)+接口+性能+安全，权重由S1配置决定。""",

    "S10": """## 当前阶段: S10 报告生成
生成测试报告和知识库归档。

**关键步骤**:
1. 组装报告 (`s10_assemble_report`) —— 12章结构
2. 生成Word报告 (`s10_generate_docx`)
3. 生成HTML报告 (`s10_generate_html`)
4. 生成Dashboard (`s10_generate_dashboard`) —— ECharts可视化
5. 保存知识库 (`s10_save_knowledge`)

**产出**: docx + html + dashboard三种格式报告。""",
}


# ==================== 上下文压缩策略 ====================

@dataclass
class CompressionConfig:
    """上下文压缩配置"""
    max_history_steps: int = 10       # 保留最近N步的完整记录
    max_observation_length: int = 200  # 单步观察截断长度
    max_thought_length: int = 100      # 思考截断长度
    compress_threshold: int = 15       # 超过N步开始压缩
    summary_prefix: str = "[SUMMARY] "


@dataclass
class PromptContext:
    """Prompt 上下文"""
    current_stage: str = ""
    completed_stages: list[str] = field(default_factory=list)
    failed_stages: list[str] = field(default_factory=list)
    step_count: int = 0
    max_steps: int = 30
    error_count: int = 0
    consecutive_errors: int = 0
    has_plan: bool = False
    project_type: str = ""
    mock_mode: bool = False


class PromptStrategyEngine:
    """
    Prompt 策略引擎
    
    职责：
    1. 根据执行上下文选择最优策略
    2. 注入阶段感知引导和Few-Shot示例
    3. 压缩对话上下文避免 token 浪费
    4. 生成自适应的 ReAct 提示
    """
    
    def __init__(self, compression_config: CompressionConfig | None = None):
        self.compression = compression_config or CompressionConfig()
        self._last_context: Optional[PromptContext] = None
        self._stage_profiles = STAGE_PROFILES
        self._few_shots = FEW_SHOT_EXAMPLES
        self._stage_templates = STAGE_AWARE_TEMPLATES
        
        # 统计
        self._total_tokens_saved = 0
        self._prompt_count = 0
    
    @property
    def total_tokens_saved(self) -> int:
        return self._total_tokens_saved
    
    def select_strategy(self, context: PromptContext) -> PromptStrategy:
        """选择当前最优策略"""
        self._last_context = context
        
        # 连续错误 → 错误恢复
        if context.consecutive_errors >= 2:
            return PromptStrategy.ERROR_RECOVERY
        
        # 有阶段信息 → 阶段感知
        if context.current_stage:
            return PromptStrategy.STAGE_AWARE
        
        # 已完成多阶段 → 快速通道
        if len(context.completed_stages) >= 5:
            return PromptStrategy.FAST_TRACK
        
        return PromptStrategy.STANDARD
    
    def build_stage_prompt(self, stage: str) -> str:
        """构建阶段感知的引导 Prompt"""
        template = self._stage_templates.get(stage.upper(), "")
        profile = self._stage_profiles.get(stage.upper())
        
        if not template and not profile:
            return ""
        
        parts = []
        if template:
            parts.append(template)
        
        if profile and profile.tips:
            parts.append("\n**阶段提示**:")
            for tip in profile.tips:
                parts.append(f"  - {tip}")
        
        return "\n".join(parts)
    
    def get_few_shots(self, tool_name: str = "", stage: str = "") -> list[dict]:
        """获取 Few-Shot 示例"""
        examples = []
        
        # 1. 工具特定示例
        if tool_name and tool_name in self._few_shots:
            examples.extend(self._few_shots[tool_name])
        
        # 2. 阶段示例
        if stage and not tool_name:
            profile = self._stage_profiles.get(stage.upper())
            if profile and profile.key_tools:
                for tool in profile.key_tools[:2]:  # 最多取2个工具的示例
                    if tool in self._few_shots:
                        examples.extend(self._few_shots[tool])
        
        return examples[:3]  # 最多3个示例，控制token
    
    def get_error_recovery_prompt(self, error_context: str = "") -> str:
        """构建错误恢复引导 Prompt"""
        examples = self._few_shots.get("error_recovery", [])
        
        parts = [
            "## [ERR_RECOVERY] 错误恢复模式",
            "当前执行遇到异常，需要分析原因并选择恢复策略。",
            "",
            "**可选恢复策略**:",
            "1. **重试**: 可能是临时故障，重新执行同一工具",
            "2. **降级**: 使用替代方案（如跳过UI测试，仅执行接口测试）",
            "3. **跳过**: 非关键阶段可以跳过，在报告中标注",
            "",
        ]
        
        if error_context:
            parts.append(f"**当前错误**: {error_context}")
            parts.append("")
        
        if examples:
            parts.append("**参考案例**:")
            for ex in examples[:2]:
                parts.append(f"- 情境: {ex['situation']}")
                parts.append(f"  推理: {ex['thought']}")
                parts.append(f"  行动: {ex['action']}")
            parts.append("")
        
        parts.append("请分析错误原因，选择最合适的恢复策略。")
        return "\n".join(parts)
    
    def get_fast_track_prompt(self, completed_stages: list[str]) -> str:
        """构建快速通道引导 Prompt"""
        all_stages = ["S1", "S2", "S3", "S4", "S5", "S6", "S7", "S8", "S9", "S10"]
        remaining = [s for s in all_stages if s not in completed_stages]
        
        parts = [
            "## [FAST_TRACK] 快速通道模式",
            f"已完成 {len(completed_stages)}/{len(all_stages)} 个阶段。",
        ]
        
        if remaining:
            parts.append(f"剩余阶段: {', '.join(remaining)}")
            
            # 推荐下一步
            for stage in remaining:
                profile = self._stage_profiles.get(stage)
                if profile and profile.key_tools:
                    parts.append(f"\n**{stage}** ({profile.name}): 优先执行 `{profile.key_tools[0]}`")
                    break
        
        parts.append("\n请直接执行剩余步骤，避免不必要的推理。")
        return "\n".join(parts)
    
    def compress_history(self, steps: list[dict]) -> list[dict]:
        """
        压缩对话历史
        
        策略：
        1. 最近N步保持完整
        2. 更早的步骤截断observation和thought
        3. 超过阈值时，将最早步骤合并为摘要
        """
        if len(steps) <= self.compression.compress_threshold:
            return steps
        
        compressed = []
        split_point = len(steps) - self.compression.max_history_steps
        
        # 早期步骤合并为摘要
        if split_point > 0:
            early_steps = steps[:split_point]
            summary_parts = []
            for step in early_steps:
                action = step.get("action", "")
                obs = step.get("observation", "")[:50]
                status = "✅" if "✅" in obs else "❌"
                summary_parts.append(f"{status} {action}")
            
            summary_step = {
                "thought": f"{self.compression.summary_prefix}已完成 {len(early_steps)} 步: {'; '.join(summary_parts)}",
                "action": "",
                "observation": "",
            }
            compressed.append(summary_step)
        
        # 最近步骤保持（截断长文本）
        for step in steps[split_point:]:
            truncated = dict(step)
            if len(truncated.get("observation", "")) > self.compression.max_observation_length:
                truncated["observation"] = truncated["observation"][:self.compression.max_observation_length] + "..."
            if len(truncated.get("thought", "")) > self.compression.max_thought_length:
                truncated["thought"] = truncated["thought"][:self.compression.max_thought_length] + "..."
            compressed.append(truncated)
        
        return compressed
    
    def get_stage_profile(self, stage: str) -> Optional[StageProfile]:
        """获取阶段画像"""
        return self._stage_profiles.get(stage.upper())
    
    def get_next_stage_hint(self, completed_stages: list[str]) -> str:
        """根据已完成阶段推断下一阶段并给出提示"""
        all_stages = ["S1", "S2", "S3", "S4", "S5", "S6", "S7", "S8", "S9", "S10"]
        remaining = [s for s in all_stages if s.upper() not in [c.upper() for c in completed_stages]]
        
        if not remaining:
            return "所有阶段已完成，请生成最终报告。"
        
        next_stage = remaining[0]
        profile = self._stage_profiles.get(next_stage)
        
        if profile:
            return f"下一阶段: {next_stage} ({profile.name})。核心工具: {', '.join(profile.key_tools[:2])}"
        
        return f"下一阶段: {next_stage}"
    
    def build_tool_recommendation(
        self,
        stage: str,
        completed_tools: list[str],
        failed_tools: list[str],
    ) -> list[str]:
        """
        根据当前阶段和已完成工具，推荐下一步应执行的工具
        
        Returns:
            推荐的工具名列表（优先级排序）
        """
        profile = self._stage_profiles.get(stage.upper())
        if not profile:
            return []
        
        recommended = []
        for tool in profile.key_tools:
            if tool not in completed_tools and tool not in failed_tools:
                recommended.append(tool)
        
        return recommended
