# AI Agent v2.0 架构设计

## 1. 架构演进

### 当前（v1.0 Pipeline 模式）
```
main.py → MasterAgent.run() → S1→S2→...→S10 固定链路
                                  ↓
                          PipelineData 内存流转
```
- 硬编码执行顺序，不可动态调整
- 阶段间依赖写死在 `_run_sX()` 方法中
- 无法根据中间结果做智能决策
- 无法与用户交互式协作

### 目标（v2.0 Agent 模式）
```
用户/CLI → AgentEngine.run()
              ↓
         ReAct 循环（推理→行动→观察）
              ↓
         Tool Registry（S1-S10 + 额外工具）
              ↓
         LLM 后端（OpenAI/DeepSeek/Qwen/Ollama）
```
- LLM 驱动的 ReAct 推理循环
- 动态选择和编排工具
- 根据执行结果自主调整策略
- 支持人机交互（ask_user 工具）
- Pipeline 模式保留，作为确定性执行路径

## 2. 核心组件

### 2.1 ReAct 引擎 (`engine.py`)
```python
class AgentEngine:
    """ReAct 推理引擎"""
    
    def run(self, task: str) -> AgentResult:
        while not done:
            # Reasoning: LLM 分析当前状态，决定下一步
            thought = self._think(context)
            
            # Action: 选择并执行 Tool
            action = self._act(thought)
            
            # Observation: 收集执行结果
            observation = self._observe(action)
            
            # 更新上下文，进入下一轮
            context = self._update(context, thought, action, observation)
```

关键设计：
- 最大循环次数限制（防死循环）
- 异常捕获与重试机制
- 成本控制（token 用量追踪）
- 优雅退出（半完成状态也能产出报告）

### 2.2 Tool 框架 (`tools/`)
```python
class BaseTool(ABC):
    """工具基类 - 兼容 OpenAI Function Calling 格式"""
    name: str
    description: str
    parameters: dict  # JSON Schema
    
    def execute(self, **kwargs) -> ToolResult:
        """执行工具逻辑"""
    
    def to_openai_function(self) -> dict:
        """转换为 OpenAI FC 格式"""

class ToolRegistry:
    """工具注册中心"""
    def register(self, tool: BaseTool) -> None
    def get(self, name: str) -> BaseTool
    def get_all_functions(self) -> list[dict]  # 供 LLM 调用
```

### 2.3 LLM 后端 (`llm/`)
```python
class BaseLLM(ABC):
    """LLM 抽象层"""
    def chat(self, messages: list, tools: list = None) -> LLMResponse

class OpenAILLM(BaseLLM):
    """支持 OpenAI / DeepSeek / Qwen 等兼容 API"""
    
class OllamaLLM(BaseLLM):
    """支持本地 Ollama 部署"""
```

统一接口，切换 LLM 只需改配置。

### 2.4 Prompt 系统 (`prompts/`)
- `system.md`: Agent 系统提示（角色定义、能力边界、输出格式）
- `tools_guide.md`: 工具使用指南（何时用哪个工具、参数说明）
- `reasoning_template.md`: ReAct 推理模板

### 2.5 Memory 系统 (`memory/`)
- **ShortTermMemory**: 当前会话的对话历史 + 工具调用记录
- **LongTermMemory**: 跨会话的项目经验（SQLite 持久化）
- **WorkingMemory**: 替代 PipelineData，存储中间计算结果

## 3. S1-S10 Tool 映射

| Tool 名称 | 对应 Skill | 核心输入 | 核心输出 |
|-----------|-----------|---------|---------|
| `parse_config` | S1-ConfigParser | config_path | project_config |
| `extract_requirements` | S1-RequirementExtractor | project_config | requirements |
| `classify_project` | S1-ProjectClassifier | project_type, base_url | classification |
| `configure_weights` | S1-WeightConfigurator | project_type | weight_config |
| `analyze_changes` | S1-ChangeAnalyzer | requirements, history | change_analysis |
| `generate_strategy` | S2-StrategyGenerator | project_type, priority | strategy |
| `trim_scope` | S2-ScopeTrimmer | change_type, requirements | scope |
| `estimate_resources` | S2-ResourceEstimator | case_counts | resource_estimate |
| `generate_api_cases` | S3-APICaseGenerator | openapi_result / manual_spec | api_cases |
| `generate_ui_cases` | S3-UICaseGenerator | page_specs | ui_cases |
| `generate_perf_cases` | S3-PerfCaseGenerator | api_list, scenarios | perf_scenarios |
| `generate_security_cases` | S3-SecurityCaseGenerator | api_list, auth_info | security_checks |
| `check_connectivity` | S4-ConnectivityChecker | base_url, endpoints | connectivity |
| `prebuild_auth` | S4-AuthPrebuilder | auth_config | auth_pool |
| `check_health` | S4-HealthChecker | base_url | health_status |
| `execute_ui_tests` | S5-UIExecutionEngine | ui_cases, base_url | ui_results |
| `execute_api_tests` | S6-DependencyExecutor | api_cases, auth_pool | api_results |
| `run_performance` | S7-JMeterController | perf_scenarios | perf_results |
| `analyze_stability` | S7-CVStabilityDetector | perf_results | stability_results |
| `analyze_bottleneck` | S7-PartialCorrelationAnalyzer | perf_results | bottleneck_results |
| `run_security_scan` | S8-ZAPController | base_url, scan_config | zap_results |
| `detect_business_vulns` | S8-BusinessSecurityEngine | api_results, auth_pool | business_vulns |
| `filter_false_positives` | S8-FalsePositiveFilter | raw_alerts | filtered_alerts |
| `build_attack_chains` | S8-AttackChainBuilder | filtered_alerts | attack_chains |
| `aggregate_results` | S9-ResultAggregator | all_results | aggregated_result |
| `evaluate_quality` | S9-QualityEvaluator | aggregated_result, weights | quality_score |
| `assess_risk` | S9-RiskAssessor | quality_score, vulns | risk_assessment |
| `decide_release` | S9-ReleaseDecider | quality_score, risk | release_decision |
| `assemble_report` | S10-ReportAssembler | all_data | report_chapters |
| `generate_docx` | S10-TemplateEngine | report_chapters | docx_path |
| `generate_html` | S10-TemplateEngine | report_chapters | html_path |
| `generate_dashboard` | S10-DashboardGenerator | report_data | dashboard_path |
| `save_knowledge` | S10-KnowledgeStore | key, content | store_result |

额外工具：
| Tool 名称 | 用途 |
|-----------|------|
| `ask_user` | 向用户提问，获取澄清或决策 |
| `analyze_error` | 分析错误信息，给出修复建议 |
| `adjust_strategy` | 根据中间结果动态调整测试策略 |
| `summarize_progress` | 汇总当前执行进度 |

## 4. 文件结构

```
agent_core/
├── ARCHITECTURE.md          # 本文档
├── __init__.py
├── engine.py                # ReAct 引擎核心（含依赖注入+事件+快照+流式+阶段推断）
├── context.py               # Agent 上下文管理
├── events.py                # 事件总线 + CLI 监听器（P4）+ LLM_STREAM（P5）
├── checkpoint.py            # 断点续跑 + 状态快照（P4）
├── parallel.py              # 并行执行器（P5）
├── tools/
│   ├── __init__.py
│   ├── base.py              # BaseTool + ToolResult
│   ├── registry.py          # ToolRegistry
│   ├── dependency.py        # 依赖注入管理器（P4）
│   ├── mock_data.py         # Mock 数据工厂 + 异常模拟（P4）
│   ├── s1_tools.py          # S1 需求分析工具
│   ├── s2_tools.py          # S2 测试规划工具
│   ├── s3_tools.py          # S3 用例生成工具
│   ├── s4_tools.py          # S4 环境准备工具
│   ├── s5_tools.py          # S5 UI自动化工具
│   ├── s6_tools.py          # S6 接口自动化工具
│   ├── s7_tools.py          # S7 性能测试工具
│   ├── s8_tools.py          # S8 安全测试工具
│   ├── s9_tools.py          # S9 评估决策工具
│   ├── s10_tools.py         # S10 报告生成工具
│   └── extra_tools.py       # 额外工具
├── llm/
│   ├── __init__.py
│   ├── base.py              # BaseLLM 抽象（含 chat_stream 可选接口）
│   ├── openai_client.py     # OpenAI 兼容客户端（含流式支持）
│   ├── ollama.py            # Ollama 本地 LLM（P5）
│   ├── streaming.py         # SSE 流式输出管理器（P5）
│   ├── cache.py             # LLM 响应缓存 LRU+TTL（P5）
│   └── dummy.py             # DummyLLM 模拟（含规划模式保护）
├── planner/
│   ├── __init__.py
│   └── planner.py           # 任务规划器
├── prompts/
│   ├── __init__.py
│   ├── templates.py         # Prompt 模板管理（含策略增强）
│   └── strategy.py          # Prompt 策略引擎（P5）
├── memory/
│   ├── __init__.py
│   ├── short_term.py         # 短期记忆
│   ├── long_term.py          # 长期记忆
│   ├── working.py            # 工作记忆（替代 PipelineData）
│   └── manager.py            # 记忆管理器
└── cli/
    ├── __init__.py
    ├── repl.py               # REPL 对话模式
    ├── commands.py           # 命令处理器
    └── progress.py           # 进度展示
```

## 5. 实现优先级

### P0：核心引擎（最小可用）
- `engine.py` - ReAct 循环
- `tools/base.py` + `registry.py` - Tool 框架
- `llm/base.py` + `openai_client.py` - LLM 后端
- `prompts/templates.py` - Prompt 模板
- `context.py` - 上下文管理

### P1：S1-S10 Tool Wrapper
- 将 43 个已有模块封装为 BaseTool 子类
- `extra_tools.py` - 额外工具

### P2：Memory + Planner
- `memory/short_term.py` - 对话历史
- `memory/long_term.py` - 项目经验（SQLite）
- `memory/working.py` - 中间状态
- `planner.py` - 任务规划

### P3：入口 + 交互
- 更新 `main.py` 支持 `--agent` 模式
- 交互式 CLI（对话式执行）
- Pipeline + Agent 双模式共存

### P4：执行增强
- `tools/dependency.py` - Tool 参数依赖注入（WorkingData → 工具参数自动填充）
- `tools/mock_data.py` - Mock 数据工厂 + 异常场景模拟器
- `events.py` - 事件总线 + CLI 监听器（流式输出）
- `checkpoint.py` - 断点续跑 + 状态快照（JSON）
- DummyLLM 规划模式保护（planner 调用不消耗步骤索引）
- 工具名统一为 `sX_` 前缀格式

### P5：智能增强
- `prompts/strategy.py` - Prompt 策略引擎（阶段感知 + Few-Shot + 自适应 + 上下文压缩）
- `llm/streaming.py` - LLM 流式输出（SSE 解析 + StreamChunk + 回调 + EventBus 集成）
- `llm/ollama.py` - Ollama 本地 LLM（OpenAI 兼容 + 模型管理 + 流式支持）
- `parallel.py` - 并行执行器（S5-S8 并行组 + ThreadPool + Future 聚合 + 容错）
- `llm/cache.py` - LLM 响应缓存（LRU + TTL + Token 节省统计 + CachedLLM 代理）
- PromptManager 增强（策略感知 build_react_prompt + compress_history）
- Engine 增强（阶段推断 _infer_current_stage + 流式模式 + enable_streaming）

## 6. 关键技术决策

| 决策 | 选择 | 理由 |
|------|------|------|
| Agent 框架 | 自建轻量框架 | 不引入 LangChain 等重依赖，保持可控性 |
| Tool 格式 | OpenAI Function Calling | 行业标准，LLM 兼容性最好 |
| LLM 接口 | OpenAI 兼容 API | DeepSeek/Qwen/通义等都兼容此格式 |
| Memory 存储 | JSON + SQLite | 短期用 JSON，长期用 SQLite，够用不复杂 |
| Pipeline 共存 | 保留原有 agent.py | CI/CD 场景用 Pipeline，探索性测试用 Agent |
| 配置方式 | YAML + 环境变量 | API Key 等敏感信息走环境变量 |
