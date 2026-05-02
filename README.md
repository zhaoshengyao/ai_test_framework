# AI 全链路软件测试自动化系统

> **项目定位**：一个以 AI Agent 为核心的全链路自动化测试平台，覆盖 UI、API、性能、安全、报告 10 个阶段的端到端测试，支持 LLM 驱动的智能决策与传统 Pipeline 两种运行模式。

---

## 目录

1. [项目起源：从痛点说起](#1-项目起源从痛点说起)
2. [架构总览](#2-架构总览)
3. [S1-S10 十阶段链路](#3-s1-s10-十阶段链路)
4. [v1.0 Pipeline 模式](#4-v10-pipeline-模式)
5. [v2.0 Agent 模式（核心创新）](#5-v20-agent-模式核心创新)
6. [演进历程（17个版本的打磨）](#6-演进历程17个版本的打磨)
7. [核心技术设计](#7-核心技术设计)
8. [快速上手](#8-快速上手)
9. [目录结构](#9-目录结构)
10. [已知限制与下一步](#10-已知限制与下一步)

---

## 1. 项目起源：从痛点说起

做软件测试的同学都清楚，一个完整的测试流程涉及太多环节：

- **S1** 需求理解与测试范围确认
- **S2** 测试策略制定与资源规划
- **S3** 测试用例生成（UI/API/性能/安全）
- **S4** 测试环境就绪与认证预热
- **S5** UI 自动化测试（Playwright）
- **S6** API 接口测试
- **S7** 性能测试（JMeter）
- **S8** 安全扫描（ZAP）
- **S9** 结果汇总、质量评估与发布决策
- **S10** 报告生成（Word / HTML / Dashboard）

传统方式下，这些阶段都是工程师手动串联的，每个阶段还要写各种脚本、配置工具、对接结果。**一个项目跑完完整链路，测试工程师要搭一整套工程体系。**

这个项目的目标很简单：**你给我一个被测系统的配置文件，剩下的全部自动化。**

---

## 2. 架构总览

```
┌──────────────────────────────────────────────────────────────┐
│                        main.py                                │
│         统一入口，支持 pipeline / agent / interactive           │
└────────────┬────────────────────────┬─────────────────────────┘
             │                        │
      ┌──────▼──────┐          ┌───────▼───────┐
      │ v1.0 Pipeline │         │  v2.0 Agent   │
      │  MasterAgent  │         │  AgentEngine  │
      │  固定顺序执行 │          │  ReAct 循环   │
      └──────────────┘          └───────┬───────┘
                                         │
          ┌──────────────────────────────┼──────────────────────────────┐
          │                              │                              │
   ┌──────▼──────┐              ┌───────▼───────┐             ┌────────▼────────┐
   │  Embedded   │              │   External    │             │     Hybrid     │
   │   LLM       │              │  Agent        │             │   Provider     │
   │  (直接调用LLM)│            │  (HTTP驱动)   │             │  (LLM+确认)    │
   └─────────────┘              └───────────────┘             └────────────────┘
                                         │
                              ┌───────────▼───────────┐
                              │    DecisionProvider    │
                              │   (P6 决策解耦核心)     │
                              └───────────┬───────────┘
                                          │
          ┌────────────────────────────────┼────────────────────────────────┐
          │                                │                                │
  ┌───────▼────────┐            ┌─────────▼────────┐           ┌────────────▼─────────┐
  │  ToolRegistry   │            │    Planner       │           │    MemoryManager      │
  │  47个工具注册  │            │  任务规划器      │           │  短/长/工作三层记忆   │
  └───────┬────────┘            └─────────────────┘           └──────────────────────┘
          │
  ┌───────┴───────────────────────────────────────────────────────┐
  │                    47 个 BaseTool 子类                          │
  │  S1(6) S2(4) S3(6) S4(3) S5(3) S6(4) S7(4) S8(4) S9(4) S10(5) │
  │  Extra(4)                                                    │
  └───────────────────────────────────────────────────────────────┘
                                         │
                          ┌───────────────┼───────────────┐
                          │               │               │
                    ┌─────▼─────┐  ┌──────▼─────┐  ┌─────▼──────┐
                    │  LLM后端   │  │  外部工具   │  │  报告引擎  │
                    │DeepSeek/  │  │JMeter/ZAP/ │  │docx/html/  │
                    │ GLM/等    │  │ Playwright │  │ Dashboard  │
                    └───────────┘  └────────────┘  └────────────┘
```

### 核心设计理念

| 设计理念 | 说明 |
|---------|------|
| **LLM 优先** | 工具选择、策略调整、异常恢复全部由 LLM 推理驱动 |
| **Pipeline 兼容** | 确定性场景可走固定链路，不需要 LLM，节省 token |
| **决策解耦（P6）** | DecisionProvider 把"决策"从 Engine 剥离，支持三种驱动模式 |
| **Token 精打细算** | 按阶段过滤工具、历史截断、Schema 提示注入，避免 token 浪费 |
| **断点续跑** | 每个阶段完成自动快照，异常退出后可从断点恢复 |
| **产出隔离** | 每次执行创建独立目录（`output/run_YYYYMMDD_HHMMSS/`），不互相覆盖 |

---

## 3. S1-S10 十阶段链路

```
S1: 需求分析 ─────────────────────────────────────────────────
    输入: config.yaml
    工具: s1_parse_config / s1_extract_requirements / s1_classify_project
          s1_configure_weights / s1_analyze_changes / s1_output_requirement
    输出: 项目配置 / 需求列表 / 分类 / 权重配置 / 变更分析

S2: 测试规划 ─────────────────────────────────────────────────
    工具: s2_generate_strategy / s2_trim_scope / s2_prioritize_tests / s2_estimate_resources
    输出: 测试策略 / 精简范围 / 优先级排序 / 资源估算

S3: 用例生成 ─────────────────────────────────────────────────
    工具: s3_parse_openapi / s3_generate_api_cases / s3_generate_ui_cases
          s3_generate_perf_cases / s3_generate_security_cases / s3_validate_cases
    输出: API用例 / UI用例 / 性能场景 / 安全检查项

S4: 环境就绪 ─────────────────────────────────────────────────
    工具: s4_check_connectivity / s4_prebuild_auth / s4_check_health
    输出: 连通性报告 / 认证会话池 / 健康状态

S5: UI自动化 ─────────────────────────────────────────────────
    工具: s5_locate_element / s5_self_heal / s5_execute_ui_tests
    特点: Playwright驱动 / 元素自愈 / 浏览器泄漏防护

S6: 接口测试 ─────────────────────────────────────────────────
    工具: s6_build_request / s6_execute_api_tests / s6_assert_response / s6_auth_manager
    输出: API测试结果

S7: 性能测试 ─────────────────────────────────────────────────
    工具: s7_generate_jmx / s7_run_performance / s7_analyze_stability / s7_analyze_bottleneck
    特点: JMeter集成 / CV稳态检测 / 偏相关瓶颈定位

S8: 安全扫描 ─────────────────────────────────────────────────
    工具: s8_run_security_scan / s8_detect_business_vulns
          s8_filter_false_positives / s8_build_attack_chains
    特点: ZAP集成 / 三级误报过滤 / 攻击链构建

S9: 评估决策 ─────────────────────────────────────────────────
    工具: s9_aggregate_results / s9_evaluate_quality
          s9_assess_risk / s9_decide_release
    输出: 质量评分 / 风险评估 / 发布决策

S10: 报告生成 ────────────────────────────────────────────────
    工具: s10_assemble_report / s10_generate_docx / s10_generate_html
          s10_generate_dashboard / s10_save_knowledge
    输出: Word报告 / HTML报告 / 可视化Dashboard / 知识积累
```

---

## 4. v1.0 Pipeline 模式

Pipeline 模式是项目的起点，**确定性执行，不需要 LLM**。

```
main.py --mode pipeline
  → MasterAgent.run()
  → 固定顺序执行 S1→S2→...→S10
  → 每个阶段调用对应的 Sx_MasterTool
  → PipelineData 在阶段间流转（内存对象）
```

**特点：**
- 硬编码执行顺序，无 LLM 推理
- 速度极快（mock 模式 0.3s 全链路）
- 适合 CI/CD 集成，行为可预测
- 2026-04-25 首次 S1-S10 完整通过 ✅

---

## 5. v2.0 Agent 模式（核心创新）

v2.0 是项目的主攻方向。核心变化：**用 LLM 驱动 ReAct 推理循环，让 Agent 自己决定下一步做什么。**

### 5.1 ReAct 循环原理

```
┌─────────────┐
│  推理 (Think) │
│  LLM 分析当前状态  │
│  决定下一步工具   │
└──────┬──────┘
       │
       ▼
┌─────────────┐
│  行动 (Act)   │
│  执行 BaseTool │
│  返回 ToolResult │
└──────┬──────┘
       │
       ▼
┌─────────────┐
│  观察 (Observe)│
│  结果注入上下文  │
│  记忆记录经验   │
└──────┬──────┘
       │
       └────────────────────→ 回到推理，直到完成
```

### 5.2 47 个工具（BaseTool 子类）

所有 S1-S10 模块被封装为标准 `BaseTool` 子类，统一接口：

```python
class BaseTool(ABC):
    name: str          # 工具名，如 "s1_parse_config"
    description: str   # 供 LLM 理解的描述
    parameters: dict   # JSON Schema 参数定义

    def execute(self, **kwargs) -> ToolResult: ...

    def to_openai_function(self) -> dict: ...  # 转为 OpenAI FC 格式
```

47 个工具按阶段分组：
- **S1 × 6**：配置解析 / 需求提取 / 项目分类 / 权重配置 / 变更分析 / 需求输出
- **S2 × 4**：策略生成 / 范围裁剪 / 优先级排序 / 资源估算
- **S3 × 6**：OpenAPI解析 / API用例 / UI用例 / 性能用例 / 安全用例 / 用例校验
- **S4 × 3**：连通性检查 / 认证预热 / 健康检查
- **S5 × 3**：元素定位 / 元素自愈 / UI测试执行
- **S6 × 4**：请求构建 / API执行 / 断言评估 / 认证管理
- **S7 × 4**：JMX生成 / 性能运行 / 稳定性分析 / 瓶颈分析
- **S8 × 4**：ZAP扫描 / 业务漏洞检测 / 误报过滤 / 攻击链构建
- **S9 × 4**：结果汇总 / 质量评估 / 风险评估 / 发布决策
- **S10 × 5**：报告组装 / DOCX / HTML / Dashboard / 知识存储
- **Extra × 4**：ask_user / analyze_error / adjust_strategy / summarize_progress

### 5.3 三层记忆系统

```
┌─────────────────────────────────────────┐
│           MemoryManager（统一管理）       │
├──────────┬──────────┬──────────────────┤
│ ShortTerm │ LongTerm │ Working          │
│ 短期记忆  │ 长期记忆  │ 工作记忆          │
├──────────┼──────────┼──────────────────┤
│ FIFO淘汰  │ SQLite   │ 替代PipelineData │
│ 对话追踪  │ 跨会话经验│ 中间计算结果      │
│ max=8条  │ 经验检索  │ 阶段+快照+待办   │
└──────────┴──────────┴──────────────────┘
```

**工作记忆**是整个系统的核心数据中心，存储：
- 各阶段产出（`project_config`、`requirements`、`api_cases` 等）
- 当前阶段推断
- Token 消耗统计
- 已完成步骤记录

### 5.4 决策解耦：三种 DecisionProvider

**这是 v2.0 P6 的核心创新**——把"下一步做什么"从 Engine 中抽离出来：

| Provider | 驱动方式 | 适用场景 |
|---------|---------|---------|
| **EmbeddedLLMProvider** | 直接调用 LLM 推理决策 | 生产主力，本地/远程 LLM 均可 |
| **ExternalAgentProvider** | HTTP API 接收外部 Agent 指令 | 多 Agent 协作，人类审核节点 |
| **HybridProvider** | LLM 自主 + 关键节点外部确认 | 高风险决策人工把控 |

Engine 只负责"执行工具 + 管理状态"，决策逻辑完全插拔。

### 5.5 Token 优化体系

真实全链路 S1-S10 约需 **300K-500K token**，系统做了大量优化：

| 优化手段 | 效果 |
|---------|------|
| 按阶段过滤工具（47→~15个/步） | 节省每次工具定义开销 |
| 对话历史截断（max=8步） | 避免历史无限膨胀 |
| 工具结果截断（obs→250字符） | 减少 observation 体量 |
| 激进压缩（高步数时进一步截断） | 超过10步自动压缩 |
| 阶段引导首步注入（B1+B3） | 帮助 LLM 快速定位 |
| Plan 缓存（完成步数变化才重算） | 减少 prompt 重建 |
| 429 自动终止（连续2次） | 避免余额耗尽后继续烧 token |
| 空转终止（连续3步无工具调用） | 防止 LLM 在原地推理 |
| mock 模式跳过 LLM 规划 | 节省~3000 token/次 |

### 5.6 快速失败机制（P0）

LLM 选错工具或参数传错是高频痛点，系统实现了**四级快速失败**：

1. **同类错误连续 3 次 → 跳过整个阶段**（同类 ImportError 不重复烧 token）
2. **同工具连续失败 2 次 → 标记跳过**（告诉 LLM 换策略）
3. **参数错误 → 自动注入正确 Schema**（LLM 收到提示后能自纠）
4. **连续 429 → 立即终止**（不白等）

### 5.7 依赖注入系统

工具的参数不需要手动传递，**系统从 WorkingData 自动填充**：

```python
# LLM 只需调用: s6_execute_api_tests()
# 系统自动注入: auth_pool（来自S4）+ api_cases（来自S3）
merged_args = dep_manager.inject(tool_name, llm_args, working_data)
```

---

## 6. 演进历程（17个版本的打磨）

项目的演进完全是由**真实运行中暴露的问题**驱动的，不是在屋子里设计出来的。

### v1.0 → v2.0：从固定链路到智能推理

| 版本 | 里程碑 |
|------|--------|
| v1.0 | Pipeline 模式 S1-S10 固定链路，通过配置文件驱动 |
| **v2.0** | Agent 模式 ReAct 引擎，LLM 驱动决策 |

### P0-P6 分阶段构建

| 阶段 | 完成版本 | 内容 |
|------|---------|------|
| P0 | v2.0 | ReAct 引擎 + Context + Tools + LLM + Prompts |
| P1 | v2.0 | 47个 BaseTool 子类封装（s1-s10_tools + extra_tools） |
| P2 | v2.0 | Memory三层（短/长/工作）+ Planner + DummyLLM |
| P3 | v2.0 | 交互式CLI（REPL+12命令+进度条）+ 三模式入口 |
| P4 | v2.0 | 依赖注入+MockData+EventBus+Checkpoint |
| P5 | v2.0 | PromptStrategy(5策略)+StreamingLLM+OllamaLLM+ParallelExecutor+LLMCache |
| P6 | v2.0 | 三种 DecisionProvider（Embedded/External/Hybrid） |

### Token 优化战役（v2.0.1 → v2.0.2）

真实全链路烧了 50 万 token 后发现太贵，做了系统性优化：
- 历史截断 10 步 + 工具按阶段过滤
- System Prompt 精简（1200→295字符）
- 工具结果截断（3000→500→250字符）
- 连续 429 自动终止

**结果**：token 消耗降低 40-50%，从约 50 万降到约 25-30 万。

### 真实 LLM 联调（v2.0.8 → v2.0.10）

DeepSeek 首次联调时遇到 OpenAI API 对话格式要求：
- `assistant` 消息的 `tool_calls` 和普通 `content` 不能共存
- `tool` 角色消息必须带 `tool_call_id` 匹配

修了这个格式后 DeepSeek 才能正常做 tool calling。

### 真实全链路首跑（v2.0.14 → v2.0.16）

真实环境暴露了大量 mock 模式隐藏的问题：

| 问题 | 发现版本 | 修复 |
|------|---------|------|
| S3 OpenAPIParser 导入缺失 | v2.0.11 | 补 `__init__.py` 导出 |
| AuthSession 缺 `role` 参数 | v2.0.11 | 补参数 |
| S3 OpenAPI 404（无文档） | v2.0.14 | 加 `api_doc_type` 判断 |
| S5 coroutine 未 await | v2.0.13b | `asyncio.run()` 包装 |
| 浏览器泄漏 | v2.0.13c | `finally: teardown_browser()` |
| S7 CV 属性名 `cv`→`cv_value` | v2.0.13c | 修正 dataclass 属性名 |
| S9 dict→dataclass 转换缺失 | v2.0.15 | 新增 helper 函数 |
| S10 报告 `content` 字符串调 `.items()` | v2.0.17 | 加字符串防御 |
| `_RUN_DIR` 值拷贝陷阱 | v2.0.17 | 改为显式 `_RUN_DIR` 变量 |

### 里程碑记录

```
✅ v2.0.15  Pipeline 模式 S1-S10 首次完整通过（exit code 0）
✅ v2.0.16  Agent 模式 S1-S10 真实 LLM 首次完整通过
           40步 / 303K token / 540s，输出 docx+html+dashboard
✅ v2.0.17  产出目录改造，每次执行独立目录，互不覆盖
```

---

## 7. 核心技术设计

### 7.1 决策解耦（P6）

```
Engine 只管"执行"，Provider 只管"决策"，通过 DecisionContext 解耦。
可以随时替换 Provider（比如从 LLM 换成人工审核），Engine 不需要改。
```

### 7.2 阶段推断机制

Engine 不需要 LLM 告诉自己在哪个阶段，而是根据 WorkingData 的字段是否存在**自动推断**：

```python
def _infer_current_stage(self, ctx):
    if wd.report_files:      return "S10"
    if wd.release_decision:  return "S9"
    if wd.attack_chains:     return "S8"
    if wd.bottleneck_results:return "S7"
    if wd.api_results:       return "S6"
    if wd.ui_results:        return "S5"
    if wd.connectivity:      return "S4"
    if wd.api_cases:         return "S3"
    if wd.strategy:          return "S2"
    return "S1"
```

### 7.3 产出目录隔离

```
output/
  run_20260429_152404/
    shared/          # 阶段间数据传递
    screenshots/     # UI 截图
    reports/         # 最终报告
    checkpoints/     # 断点文件
    perf/            # JMeter 产出
  run_20260429_161009/
    ...
```

### 7.4 LLM 集成

| 模型 | 状态 | 备注 |
|------|------|------|
| DeepSeek | 可用（余额耗尽） | 72K tokens / 44.6s（仅 S1） |
| GLM-4-plus | 可用（余额耗尽） | 512K tokens / 327s（S1-S10全通） |
| **glm-4.5-air** | ✅ 主力模型 | 1200万 token 额度，支持 function calling |
| glm-4-flash | ❌ 不支持 | 不支持 tool calling |
| Ollama | 可用 | 本地部署，支持流式 |

### 7.5 专利点储备

系统内置了多项创新技术的专利点：

- **P0 核心**：偏相关瓶颈定位、场景自适应编排、预热稳态评估、接口语义越权发现、业务语义漏洞检测、CRUD链路自动编排
- **P1 重要**：业务比例动态调整、容量拐点检测、Vue3运行时定位、自愈驱动执行引擎、三级误报过滤
- **P2 一般**：跨版本退化检测、混沌+性能融合、四层递进自愈

---

## 8. 快速上手

### 环境要求

- Python 3.14.3（使用 venv：`C:\Users\Yoga X1\.workbuddy\binaries\python\envs\default\`）
- 外部工具（可选）：JMeter（D:\jmeter\）、ZAP（C:\Program Files\ZAP\）

### 运行命令

```bash
# === v1.0 Pipeline 模式（确定性，无需 LLM）===
python main.py --config projects/stablewatch_config.yaml --mode pipeline --mock

# === v2.0 Agent 模式 mock（验证逻辑，0.3s 全链路）===
python main.py --config projects/stablewatch_config.yaml --mode agent --mock

# === v2.0 Agent 模式真实 LLM（GLM-4.5-air）===
python main.py --config projects/stablewatch_config.yaml --mode agent --llm glm --api-key ${GLM_API_KEY}

# === v2.0 交互模式（REPL 对话）===
python main.py --config projects/stablewatch_config.yaml --mode interactive --mock

# === 外部 Agent 驱动 ===
python main.py --config projects/stablewatch_config.yaml --mode agent --driver external --external-port 8765
```

### 配置示例

```yaml
target:
  name: "物联监测系统"
  base_url: "http://192.168.2.159:8000"
  frontend_url: "http://192.168.2.159:5173"
  api_doc_type: "markdown"   # stablewatch 无 openapi.json，用 markdown

agent:
  llm:
    provider: "zhipu"
    api_key: "${GLM_API_KEY}"
    base_url: "https://open.bigmodel.cn/api/paas/v4"
    model: "glm-4.5-air"
```

### 验证

```bash
# Mock 回归：29步全绿
# 单元测试：59/59 通过
```

---

## 9. 目录结构

```
ai_test_framework/
├── main.py                    # 统一入口（pipeline/agent/interactive）
├── agent.py                    # v1.0 MasterAgent（Pipeline 模式）
├── driver_bridge.py            # HTTP 自动驱动脚本（External Provider 用）
├── launch_engine.py            # 一体化启动器
├── config_template.yaml       # 配置模板
├── test_config.yaml            # 联调配置
├── requirements.txt           # Python 依赖
│
├── agent_core/                 # v2.0 Agent 核心
│   ├── engine.py              # ReAct 引擎（含 P0-P6 所有核心逻辑）
│   ├── context.py             # AgentContext / WorkingData / StepRecord
│   ├── events.py              # EventBus + CLIEventListener
│   ├── checkpoint.py          # 断点续跑
│   ├── parallel.py           # 并行执行器
│   ├── ARCHITECTURE.md        # 架构设计文档
│   │
│   ├── tools/                # 47个工具
│   │   ├── base.py           # BaseTool + ToolResult
│   │   ├── registry.py       # ToolRegistry
│   │   ├── dependency.py     # 依赖注入
│   │   ├── mock_data.py      # MockDataFactory + ExceptionSimulator
│   │   ├── s1_tools.py ~ s10_tools.py
│   │   └── extra_tools.py
│   │
│   ├── llm/                  # LLM 后端
│   │   ├── base.py           # BaseLLM
│   │   ├── openai_client.py  # OpenAI/DeepSeek/GLM 兼容
│   │   ├── ollama.py         # Ollama 本地
│   │   ├── streaming.py      # SSE 流式
│   │   ├── cache.py          # LRU+TTL 缓存
│   │   └── dummy.py          # DummyLLM（mock 模式）
│   │
│   ├── decision/             # P6 决策解耦
│   │   ├── base.py          # DecisionContext + DecisionProvider 抽象
│   │   ├── embedded.py      # EmbeddedLLMProvider
│   │   ├── external.py       # ExternalAgentProvider（HTTP）
│   │   └── hybrid.py        # HybridProvider
│   │
│   ├── memory/               # 三层记忆
│   │   ├── short_term.py
│   │   ├── long_term.py
│   │   ├── working.py
│   │   └── manager.py
│   │
│   ├── planner/              # 任务规划器
│   │   └── planner.py
│   │
│   ├── prompts/              # Prompt 管理
│   │   ├── templates.py
│   │   └── strategy.py       # P5 策略引擎
│   │
│   └── cli/                  # 交互界面
│       ├── repl.py
│       ├── commands.py
│       └── progress.py
│
├── tests/                     # 单元测试（59个）
├── reports/                   # 报告输出目录
├── output/                    # 执行产出（run_YYYYMMDD_HHMMSS/）
├── screenshots/               # UI 截图
├── performance_results/       # JMeter 产出
├── projects/                 # 被测系统配置
│   └── stablewatch_config.yaml
└── shared/                    # 跨模块共享
    └── ...
```

---

## 10. 已知限制与下一步

### 已知限制

| 限制 | 说明 |
|------|------|
| **S8 ZAP 环境** | ZAP 未启动时 S8 跳过，属环境限制非架构问题 |
| **S10 save_knowledge** | `KnowledgeEntry` 缺 `entry_id`，小 bug 待修 |
| **StableWatch OpenAPI** | 无公开 OpenAPI 文档，S3 需直传 endpoints |
| **Token 成本** | 全链路 300K token，线上需考虑成本优化 |

### 下一步方向

1. **真实项目常态化运行**：物联监测系统稳定接入
2. **Ollama 本地化**：零 token 成本，完全私有化
3. **多 Agent 协作**：External Provider 接入人工审核节点
4. **性能测试自动化**：JMeter 并行化 + 结果自动分析
5. **知识积累闭环**：长期记忆系统持续沉淀测试经验

---

## 技术栈

| 组件 | 技术 |
|------|------|
| 语言 | Python 3.14.3 |
| LLM | GLM-4.5-air / DeepSeek / Ollama |
| LLM 接口 | OpenAI 兼容 API（Function Calling） |
| UI 自动化 | Playwright |
| API 测试 | httpx |
| 性能测试 | JMeter |
| 安全扫描 | OWASP ZAP |
| 报告生成 | python-docx / HTML / ECharts |
| 测试框架 | pytest（59个单元测试） |

---

*项目当前版本：v2.0.17（产出目录改造 + S10 报告修复）*  
*最后更新：2026-04-29*
