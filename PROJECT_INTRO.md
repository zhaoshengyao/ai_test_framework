# AI 全链路测试自动化系统

## 架构设计与迭代演进

> 这不是一份功能清单。这是一份设计复盘——记录了一个测试工程师从零开始搭建这套系统，每次遇到什么问题，为什么要做这个设计决策，以及架构是怎么一步步演变成今天这个样子的。

---

## 1. 起点：一个朴素的想法

测试工作十个阶段，每个阶段都要写脚本、搭环境、配工具。

**最初的想法很简单：能不能写一个脚本，把这十个阶段串起来，上一阶段的输出自动流到下一阶段？**

于是有了 v1.0：

```
config.yaml
  → S1需求分析 → S2策略规划 → S3用例生成 → S4环境准备
  → S5 UI测试 → S6 API测试 → S7性能测试 → S8安全扫描
  → S9评估决策 → S10报告生成
```

代码结构也是朴素的：每个阶段一个 `run_Sx()` 方法，里面调对应的模块，阶段间用 `PipelineData` 传数据。

这个版本跑通了，Mock 模式下 0.3 秒全链路。

**但很快遇到了瓶颈。**

---

## 2. 第一个瓶颈：硬编码链路的局限

Pipeline 模式有个根本问题：**下一个阶段做什么，是由上一个阶段的结果决定的，但代码不知道。**

举个例子：

- S3 要生成用例，但用例的数量和类型取决于 S2 的策略分析结果
- S5 的 UI 测试策略，取决于 S3 生成的用例内容
- S9 的评估权重，要根据 S1 的项目分类动态调整

这些"根据中间结果调整后续行为"的逻辑，Pipeline 写不了。要么硬编码大量 if-else，要么每次遇到新场景就改代码。

**必须引入推理能力。**

---

## 3. v2.0 的核心设计：ReAct 循环

### 3.1 决策权交给 LLM

解决思路很直接：**不写死执行顺序，让 LLM 看到当前状态，自己决定下一步做什么。**

这就是 ReAct（Reasoning + Action + Observation）模式：

```
LLM 看到：
  - 当前任务是什么
  - 到哪个阶段了（从工作数据推断）
  - 前面跑出了什么结果
  - 现在有哪些工具可用

LLM 决定：下一步调哪个工具
工具执行 → 返回结果 → LLM 继续推理 → 直到完成
```

这就是 v2.0 的核心：`AgentEngine` = ReAct 循环引擎。

### 3.2 架构图：Engine 的位置

```
┌──────────────────────────────────────────────────────┐
│                    AgentEngine                        │
│                   （ReAct 循环）                       │
│  ┌────────────────────────────────────────────────┐  │
│  │  while not done:                               │  │
│  │    1. build_react_prompt()  ← 拼提示词           │  │
│  │    2. llm.chat()            ← LLM 推理决策        │  │
│  │    3. registry.execute()   ← 执行工具           │  │
│  │    4. update_working_data() ← 更新工作数据       │  │
│  │    5. memory.record()       ← 记录经验           │  │
│  └────────────────────────────────────────────────┘  │
└────────────────────┬───────────────────────────────┘
                     │
          ┌───────────┼────────────────┐
          ▼           ▼                ▼
    ┌──────────┐ ┌──────────┐   ┌────────────┐
    │ToolRegistry│ │Memory   │   │  Planner   │
    │ 47个工具  │ │三层记忆  │   │  任务规划  │
    └──────────┘ └──────────┘   └────────────┘
```

Engine 只负责三件事：**推理 → 执行 → 状态管理**。

### 3.3 阶段推断：不用 LLM 告诉我在哪

一个关键设计决策：Engine 不依赖 LLM 来判断当前在哪个阶段。

如果 LLM 每次都要说"我现在在 S3"，就浪费了一次调用。

**解决方案：从 WorkingData 的字段是否存在，自动推断阶段：**

```python
def _infer_current_stage(self, ctx):
    if wd.report_files:       return "S10"  # 报告文件有了 → S10完成
    if wd.release_decision:    return "S9"   # 决策有了 → S9完成
    if wd.attack_chains:       return "S8"
    if wd.bottleneck_results:  return "S7"
    if wd.api_results:         return "S6"
    if wd.ui_results:          return "S5"
    if wd.connectivity:         return "S4"
    if wd.api_cases:           return "S3"
    if wd.strategy:            return "S2"
    return "S1"
```

这样 LLM 只需要关注"我要做什么工具"，不需要关注"我在哪个阶段"。

### 3.4 工具按阶段过滤：47个太多，每次只给 LLM 看相关的

OpenAI Function Calling 格式要求把**所有工具定义**随每次请求发给 LLM。

47 个工具，每个描述 100 字符，每次请求光是工具定义就 4700 token，30 步下来白烧 14 万 token。

**设计决策：按阶段过滤工具列表。**

```python
def _get_stage_tools(self, current_stage):
    # 当前阶段 + 前一阶段（可能补执行）+ 后一阶段（提前感知）
    stages = ["S1",...,"S10"]
    idx = stages.index(current_stage)
    result = stage_tool_map[current_stage]          # 当前
    if idx > 0:   result |= stage_tool_map[stages[idx-1]]  # 前
    if idx < 9:   result |= stage_tool_map[stages[idx+1]]   # 后
    return result   # 约 15 个工具 / 次
```

**效果：工具定义从 4700 token/次降到约 1500 token/次。**

---

## 4. P1：47 个工具的统一封装

### 4.1 问题：原有模块不兼容 LLM 调用

原有 S1-S10 的 43 个模块是独立的 Python 函数/类，LLM 无法直接调用。

**需要解决两个问题：**
1. 统一接口：LLM 怎么告诉 Engine"我要调用这个工具"？
2. 参数传递：LLM 怎么知道每个工具需要什么参数？

### 4.2 设计：BaseTool 抽象层

```python
class BaseTool(ABC):
    name: str                    # 工具名，LLM 用这个来调用
    description: str              # 描述，LLM 用这个来理解何时调用
    parameters: dict              # JSON Schema，LLM 用这个来构造参数

    def execute(self, **kwargs) -> ToolResult:
        """实际执行逻辑，调用原有模块"""

    def to_openai_function(self) -> dict:
        """转成 OpenAI Function Calling 格式"""
```

每个原有模块对应一个 `sX_xxxTool(BaseTool)` 子类，**原有模块逻辑完全不动，只在外面包了一层封装**。

```python
class s1_parse_configTool(BaseTool):
    name = "s1_parse_config"
    description = "解析配置文件，获取项目基础信息"
    parameters = {
        "type": "object",
        "properties": {"config_path": {"type": "string"}},
        "required": ["config_path"]
    }

    def execute(self, config_path: str) -> ToolResult:
        # 调原有的 ConfigParser 模块
        result = ConfigParser.parse(config_path)
        return ToolResult(success=True, data=result)
```

这样 LLM 通过 Function Calling 格式调用工具，Engine 通过 `ToolRegistry` 执行。

### 4.3 注册中心：工具的"电话簿"

```python
class ToolRegistry:
    def register(self, tool: BaseTool): ...
    def execute(self, name: str, **kwargs) -> ToolResult: ...
    def get_all_functions(self) -> list[dict]:  # 供 LLM 调用
```

Engine 启动时调用 `register_all_tools()`，把 47 个工具全部注册，后续通过名字查表执行。

---

## 5. P2：三层记忆——替代 PipelineData

### 5.1 Pipeline 模式的数据传递方式

Pipeline 模式用 `PipelineData` 在阶段间传数据：

```python
class PipelineData:
    project_config = None     # S1 产出
    requirements = []         # S1 产出
    strategy = None          # S2 产出
    api_cases = []           # S3 产出
    # ... 几十个字段
```

优点是简单直接，缺点是**没有历史、没有经验积累、上下文全部靠全局变量**。

### 5.2 Agent 模式需要什么

Agent 模式下，数据要支持：
- **跨步骤引用**：S5 的工具要能读到 S3 的用例，S9 要能读到所有前面阶段的结果
- **动态写入**：每个工具执行完把结果写进去，不需要提前定义所有字段
- **持久化**：跑了一半中断，下次要从断点恢复
- **经验积累**：同一个被测系统跑第二次，Agent 应该记得上次怎么跑的

### 5.3 三层记忆的设计

```
┌─────────────────────────────────────────────┐
│              MemoryManager（统一管理）         │
├─────────────┬─────────────┬─────────────────┤
│  ShortTerm   │   LongTerm  │    Working      │
│   短期记忆    │   长期记忆   │    工作记忆     │
├─────────────┼─────────────┼─────────────────┤
│ 本次会话的   │ 跨会话经验   │ 当前工作状态    │
│ 对话历史    │ 知识沉淀     │ 替代PipelineData│
│ FIFO淘汰    │ SQLite持久化 │ 动态字段写入   │
│ max=8条    │ 经验检索     │ 阶段推断        │
└─────────────┴─────────────┴─────────────────┘
```

**为什么这样分：**

- **短期记忆**处理 LLM 对话的上下文窗口，直接影响 token 消耗，所以要严格限制数量并支持历史压缩
- **长期记忆**处理"这个被测系统上次跑的时候 S5 失败了，用了自愈才成功"这种跨会话经验
- **工作记忆**替代 PipelineData 的核心职责，同时承担阶段推断功能

**WorkingData 的设计决策：动态字段字典，而非固定 dataclass**

最初也想过用固定字段的 dataclass，但测试阶段发现字段数量会不断增长。改用动态字典：

```python
class WorkingData:
    def __getattr__(self, name):
        return self._data.get(name)

    def __setattr__(self, name, value):
        if name == '_data':
            super().__setattr__(name, value)
        else:
            self._data[name] = value
```

工具执行完后只需要 `setattr(wd, 'api_cases', result)`，不需要修改 dataclass 定义。

---

## 6. P4：依赖注入——LLM 不需要知道所有参数

### 6.1 问题：LLM 不知道上游结果

LLM 决定调用 `s6_execute_api_tests`（S6 接口测试），但这个工具需要两个参数：
- `auth_pool`：来自 S4 的认证预热结果
- `api_cases`：来自 S3 的用例生成结果

LLM 怎么知道这些？让用户每次手动传？还是在 prompt 里写"记得先看看 S4 和 S3 的结果"？

**都不是。**

### 6.2 设计：依赖自动注入

```python
class ToolDependencyManager:
    DEPENDENCIES = {
        "s6_execute_api_tests": {
            "auth_pool": {"source": "working_data", "field": "auth_pool"},
            "api_cases":  {"source": "working_data", "field": "api_cases"},
        },
        "s9_evaluate_quality": {
            "aggregated_result": {"source": "working_data", "field": "aggregated_result"},
            "weight_config":      {"source": "working_data", "field": "weight_config"},
        },
        # ... 每个工具的依赖声明
    }

    def inject(self, tool_name, llm_args, working_data):
        """把 LLM 没传的参数，从 working_data 自动填进去"""
        deps = self.DEPENDENCIES.get(tool_name, {})
        for field_name, spec in deps.items():
            if field_name not in llm_args:  # LLM 没传
                value = getattr(working_data, spec["field"], None)
                if value is not None:
                    llm_args[field_name] = value
        return llm_args
```

**LLM 只需要传自己知道的部分，其他由系统自动补全。**

效果：
- LLM 调用工具时不需要背每个工具的完整参数列表
- 阶段间的数据依赖完全自动化
- 新增工具只需要声明依赖，不需要改调用方

### 6.3 Mock 数据工厂：mock 和真实模式无缝切换

真实模式和 mock 模式的核心区别是"工具执行逻辑是否调用真实工具"。通过 MockDataFactory 统一处理：

```python
class MockDataFactory:
    @staticmethod
    def get_mock_data(tool_name, **kwargs):
        # 根据工具名和参数，返回预制的 mock 数据
        if tool_name == "s1_parse_config":
            return {"project_name": "测试项目", "project_type": "internal"}
        if tool_name == "s3_generate_api_cases":
            return generate_api_mock_cases(kwargs.get("count", 10))
        ...
```

Engine 执行时，mock 模式下优先走 MockDataFactory，真实模式下走注册的工具。这个切换对上层代码完全透明。

---

## 7. Token 优化：真实跑出来的代价

### 7.1 第一次真实全链路：烧了 50 万 token

DeepSeek 首次联调时真实跑了一次 S1-S7（余额耗尽停在 S7）：
- 30 步，202,421 tokens，117 秒
- S1 阶段因为 ImportError 同一个错误连续失败了 5 次，每次 LLM 都在重试
- S2 阶段传错了参数（`strategy` 应该是 `change_level`），同一个错误 4 次

**50 万 token 烧完了，S7 还没跑完。**

### 7.2 问题诊断：五个浪费点

```
问题 1：同类错误不跳过
  S1 5个工具报同一个 ImportError → LLM 继续调，不终止
  → 浪费：5次 × ~6K token = 30K token

问题 2：参数传错不自纠
  s2_trim_scope 传了不存在的参数 strategy
  LLM 收到错误后，继续传同样的错误参数
  → 浪费：4次 × ~7K token = 28K token

问题 3：工具失败不计入失败计数
  只有 LLM 调用失败才计数，工具失败不影响
  → LLM 不知道该换策略

问题 4：工具描述截断过度
  原来截断到 80 字符，LLM 看不懂参数名
  → 改到 120 字符

问题 5：历史无限增长
  30步 = 58条历史消息，每次全量发送
  → 加截断逻辑
```

### 7.3 四级快速失败机制

基于真实运行数据，设计了四级失败处理：

```
Level 1：参数错误 → 自动注入正确 Schema
  工具返回"未知参数 strategy" → 引擎找到该工具的 JSON Schema，追加到 observation
  LLM 收到提示，下次调用用正确参数

Level 2：同工具连续失败 2次 → 标记跳过
  告诉 LLM"这个工具别调了，换策略"

Level 3：同类错误连续 3次 → 跳过整个阶段
  S1 全阶段 ImportError → 直接跳过 S1，进 S2

Level 4：连续 2次 429 → 终止执行
  API 余额不足时不再继续烧 token
```

**这个机制是从真实运行数据里迭代出来的，不是拍脑袋设计的。**

### 7.4 Token 节省数据

| 优化项 | 节省量估算 |
|-------|-----------|
| 工具过滤（47→15个/次） | ~20K token/全链路 |
| 历史截断（58条→max 8条） | ~30K token/全链路 |
| 激进压缩（超过10步后） | ~15K token/全链路 |
| mock 模式跳过 LLM 规划 | ~3K token/次 |
| Plan 缓存 | ~5K token/全链路 |
| **合计节省** | **约 40-50%** |

---

## 8. P6：决策解耦——最关键的设计决策

### 8.1 问题：Engine 职责太重

最初的 Engine 是这样的：

```python
class AgentEngine:
    def run(self, task):
        for step in range(max_steps):
            # 推理：直接调 LLM
            response = self.llm.chat(messages)

            # 决策：根据 response 决定下一步
            if response.has_tool_calls:
                for tc in response.tool_calls:
                    self.registry.execute(tc.name, tc.arguments)
```

这个设计有两个问题：

1. **决策逻辑和执行逻辑耦合**：如果要换成外部 Agent 来驱动决策，Engine 代码要大改
2. **无法支持混合模式**：有些决策想用 LLM，有些想人工确认，没法灵活切换

### 8.2 设计：DecisionProvider 抽象

**核心思路：把"决定下一步做什么"从 Engine 里抽离出来。**

```python
class DecisionProvider(ABC):
    """决策提供者抽象——Engine 不关心决策是怎么来的"""
    @abstractmethod
    def decide(self, ctx: DecisionContext) -> Decision:
        """根据上下文做出决策"""

    @abstractmethod
    def on_observation(self, tool_name: str, result: str, success: bool):
        """工具执行结果反馈给 Provider"""
```

Engine 现在变成：

```python
class AgentEngine:
    def __init__(self, ..., decision_provider: DecisionProvider = None):
        self.decision_provider = decision_provider

    def run(self, task):
        for step in range(max_steps):
            if self.decision_provider:
                # Provider 决策模式
                decision = self.decision_provider.decide(ctx)
                self._execute_decision(decision, ctx)
            else:
                # 降级：直接 LLM 驱动（兼容旧逻辑）
                response = self.llm.chat(messages)
                ...
```

### 8.3 三种实现：Embedded / External / Hybrid

```
┌─────────────────────────────────────────────────────┐
│              DecisionProvider（接口抽象）            │
└────────────────┬──────────────────┬────────────────┘
                 │                  │
     ┌───────────▼───┐    ┌────────▼────────┐
     │ EmbeddedLLM   │    │  ExternalAgent  │
     │ 直接调 LLM    │    │  HTTP 接收外部   │
     └───────────────┘    └─────────────────┘
                                    │
                         ┌───────────▼────────┐
                         │     Hybrid        │
                         │ LLM自主+人工确认  │
                         └───────────────────┘
```

| Provider | 工作方式 | 典型场景 |
|---------|---------|---------|
| Embedded | 直接调用 LLM 推理 | 生产主力，日常运行 |
| External | HTTP 接口接收外部 Agent 指令 | 多 Agent 协作、人工审核节点 |
| Hybrid | LLM 自主决策 + 关键节点人工确认 | 高风险决策人工把控 |

**这个设计的价值：换一种驱动方式，只需要换一个 Provider 实现，Engine 代码零改动。**

### 8.4 为什么这个设计重要

真实使用中遇到了这个场景：

> S9 评估决策阶段，LLM 生成了一个"建议发布"的决策。
> 测试工程师想看一下这个决策的依据，再决定要不要采纳。

如果是紧耦合的 Engine + LLM，这个需求需要改 Engine 代码。

有了 DecisionProvider，只需要：
1. 把 EmbeddedLLMProvider 换成 HybridProvider
2. 配置"关键决策点"（比如 s9_decide_release）触发人工确认
3. 其他逻辑完全不变

---

## 9. 产出隔离：每次运行独立目录

### 9.1 问题：报告被覆盖，断点污染

早期版本所有产出都写固定目录：

```
output/
  report.docx          ← 每次跑都被覆盖
  screenshots/         ← 上次的结果干扰这次
  checkpoints/         ← 残留断点导致奇怪行为
```

跑了多次之后，报告是空的（被上一次覆盖），断点文件让 LLM 以为已经跑到 S10 了。

### 9.2 设计：按时间戳隔离

```python
def init_run_dir():
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    run_dir = OUTPUT_DIR / f"run_{timestamp}"
    run_dir.mkdir(parents=True, exist_ok=True)
    return run_dir
```

```
output/
  run_20260429_152404/
    shared/          # 阶段间 JSON 数据传递
    screenshots/     # UI 截图
    reports/         # 最终报告（docx/html/dashboard）
    checkpoints/     # 断点文件
    perf/            # JMeter 产出
  run_20260429_161009/
    ...
```

**关键点：`SHARED_DIR` 必须用显式模块变量，不能用 `from shared import SHARED_DIR`（Python 值拷贝陷阱）。**

---

## 10. 演进路径总览

```
v1.0                     v2.0.0                    v2.0.3
Pipeline固定链路    →   ReAct循环核心框架     →   Token优化体系
(配置驱动，无LLM)       (47工具+三层记忆)         (历史截断+工具过滤)

v2.0.5                   v2.0.9                   v2.0.15
ToolResult重构           9项外部审核修复          Pipeline S1-S10首次全通
(成功判断从字符串→布尔)   (API Key环境变量)        (exit code 0)

v2.0.16                  v2.0.17
Agent真实全链路首次通过   产出目录隔离
(303K token/540s)        (run_YYYYMMDD_HHMMSS)
```

每个版本都是真实运行中遇到问题 → 分析根因 → 修复 → 验证 → 下一轮。

---

## 11. 核心架构决策回顾

| 决策 | 为什么这样做 | 替代方案 |
|------|------------|---------|
| ReAct 循环替代 Pipeline | 需要根据中间结果动态调整行为 | 硬编码 if-else（不可扩展） |
| 工具按阶段过滤 | 47 个工具全量发送太贵 | 全量发送（token 爆炸） |
| 三层记忆替代 PipelineData | 需要跨步骤引用+经验积累+断点恢复 | 固定 dataclass（字段膨胀） |
| 依赖注入替代手动传参 | LLM 不知道上游结果 | 写死在 prompt 里（不灵活） |
| DecisionProvider 决策解耦 | 要支持多种驱动方式 | LLM 写死在 Engine 里 |
| 四级快速失败 | 真实跑出来的问题 | 无失败处理（无限重试） |
| 产出目录按时间戳隔离 | 报告覆盖+断点污染 | 固定目录（污染累积） |

---

## 12. 现状与下一步

**当前状态：**
- Mock 模式：29 步 / 2,290 token / 0.3 秒（验证逻辑）
- 真实 LLM 模式：40 步 / 303K token / 540 秒（S1-S10 全通）
- 59 个单元测试全部通过

**下一步方向：**
- 多 Agent 协作：External Provider 接入人工审核节点
- 知识积累闭环：长期记忆持续沉淀测试经验
- Ollama 本地化：零 token 成本，完全私有部署
- 性能并行化：S5-S8 阶段真正并行执行

---

*本文档记录截至 v2.0.17（2026-04-29）的架构设计与迭代历程*
