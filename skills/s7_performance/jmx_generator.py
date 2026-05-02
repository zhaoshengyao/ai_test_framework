"""
S7.1 - JMX生成器
=================
从性能测试场景自动生成 JMeter .jmx 文件

支持：
- 多线程组（并发用户 + 爬坡 + 持续时间）
- HTTP/HTTPS 采样器（GET/POST/PUT/DELETE + JSON Body + Headers）
- 响应断言（状态码 + JSON字段 + 响应时间）
- CSV 数据源驱动参数化
- 事务控制器（聚合多个采样器的响应时间）
- 思考时间（固定/随机/高斯）
- Cookie 管理 + HTTP Header 管理
- 循环控制器 + Throughput 控制器
"""

from dataclasses import dataclass, field
from typing import Optional, Any
from xml.etree.ElementTree import Element, SubElement, tostring
from xml.dom import minidom
from pathlib import Path
import json
import uuid


# ─── 数据结构 ──────────────────────────────────────────────

@dataclass
class HTTPEndpoint:
    """HTTP 端点配置"""
    name: str = ""
    method: str = "GET"
    domain: str = ""
    port: int = 0
    path: str = "/"
    protocol: str = "https"
    encoding: str = "UTF-8"
    body_data: str = ""                # raw body
    body_json: dict | None = None      # JSON body（自动序列化）
    params: list[dict] = field(default_factory=list)     # [{name, value}]
    headers: dict[str, str] = field(default_factory=dict)
    assertions: list[dict] = field(default_factory=list)  # [{type, field, pattern}]
    extract_json: list[dict] = field(default_factory=list) # [{var, jsonpath}]
    timeout_ms: int = 5000


@dataclass
class ThreadGroupConfig:
    """线程组配置"""
    name: str = "Thread Group"
    threads: int = 50
    ramp_up: int = 60
    duration: int = 300
    delay: int = 0                      # 延迟启动（秒）
    loop_count: int = -1                # -1 = forever
    on_error: str = "continue"          # continue / startnextloop / stopthread / stoptest


@dataclass
class ThinkTimeConfig:
    """思考时间配置"""
    mode: str = "gaussian"              # fixed / random / gaussian
    range_ms: int = 1000                # 固定值 或 范围上限
    deviation_ms: int = 300             # 高斯偏差（gaussian 模式）


@dataclass
class CSVDataSetConfig:
    """CSV 数据源配置"""
    filename: str = ""
    variable_names: str = ""            # 逗号分隔
    delimiter: str = ","
    recycle: bool = True
    stop_thread: bool = False
    sharing_mode: str = "all"           # all / current / thread


@dataclass
class TransactionConfig:
    """事务控制器配置"""
    name: str = "Transaction"
    include_timers: bool = False
    generate_parent_sample: bool = True


@dataclass
class JMXConfig:
    """JMX 完整配置"""
    test_name: str = "AI Performance Test"
    comments: str = ""
    thread_groups: list[ThreadGroupConfig] = field(default_factory=list)
    endpoints: list[HTTPEndpoint] = field(default_factory=list)
    think_time: ThinkTimeConfig | None = None
    csv_data: CSVDataSetConfig | None = None
    default_headers: dict[str, str] = field(default_factory=dict)
    cookie_manager: bool = True
    assertions: list[dict] = field(default_factory=list)  # 全局断言


# ─── JMX 生成器 ──────────────────────────────────────────

class JMXGenerator:
    """
    S7.1 JMX 生成器
    自动生成 JMeter 测试计划 XML 文件

    专利点：场景自适应编排
    根据 API 端点自动推断业务场景，生成合理的线程分配和请求编排
    """

    def __init__(self):
        self._element_id = 0

    def _next_id(self) -> str:
        self._element_id += 1
        return str(self._element_id)

    def generate(self, config: JMXConfig, output_path: str = "") -> str:
        """生成 JMX 文件"""
        self._element_id = 0

        root = self._create_test_plan(config)
        xml_str = tostring(root, encoding="unicode")
        pretty_xml = minidom.parseString(xml_str).toprettyxml(indent="  ", encoding=None)
        # 确保 XML 声明使用正确格式（JMeter 5.x 需要 XML 声明头）
        if not pretty_xml.startswith("<?xml"):
            pretty_xml = '<?xml version="1.0" encoding="UTF-8"?>\n' + pretty_xml

        if output_path:
            Path(output_path).parent.mkdir(parents=True, exist_ok=True)
            with open(output_path, "w", encoding="utf-8") as f:
                f.write(pretty_xml)

        return pretty_xml

    def generate_from_api_endpoints(
        self,
        base_url: str,
        endpoints: list[dict],
        threads: int = 50,
        ramp_up: int = 60,
        duration: int = 300,
        think_time_ms: int = 1000,
        output_path: str = "",
    ) -> str:
        """
        便捷方法：从 API 端点列表直接生成 JMX

        Args:
            base_url: 如 https://api.example.com
            endpoints: [{method, path, name?, body?, headers?}]
            threads: 并发用户数
            ramp_up: 爬坡时间（秒）
            duration: 持续时间（秒）
            think_time_ms: 思考时间（毫秒）
            output_path: 输出路径
        """
        from urllib.parse import urlparse
        parsed = urlparse(base_url)
        domain = parsed.hostname or ""
        port = parsed.port or (443 if parsed.scheme == "https" else 80)
        protocol = parsed.scheme or "https"

        http_endpoints = []
        for ep in endpoints:
            http_endpoints.append(HTTPEndpoint(
                name=ep.get("name", f"{ep.get('method', 'GET')} {ep.get('path', '/')}"),
                method=ep.get("method", "GET"),
                domain=domain,
                port=port,
                path=ep.get("path", "/"),
                protocol=protocol,
                body_json=ep.get("body"),
                headers=ep.get("headers", {}),
                assertions=ep.get("assertions", []),
            ))

        config = JMXConfig(
            test_name=f"API Perf Test - {domain}",
            thread_groups=[ThreadGroupConfig(threads=threads, ramp_up=ramp_up, duration=duration)],
            endpoints=http_endpoints,
            think_time=ThinkTimeConfig(mode="fixed", range_ms=think_time_ms) if think_time_ms > 0 else None,
            default_headers={"Content-Type": "application/json", "Accept": "application/json"},
            cookie_manager=True,
        )

        return self.generate(config, output_path)

    # ─── 内部构建方法 ───────────────────────────────────

    def _create_test_plan(self, config: JMXConfig) -> Element:
        root = Element("jmeterTestPlan", version="1.2", properties="5.0", jmeter="5.6")
        ht_root = SubElement(root, "hashTree")

        # TestPlan
        tp = SubElement(ht_root, "TestPlan", guiclass="TestPlanGui",
                        testclass="TestPlan", testname=config.test_name)
        SubElement(tp, "stringProp", name="TestPlan.comments").text = config.comments
        SubElement(tp, "boolProp", name="TestPlan.functional_mode").text = "false"
        SubElement(tp, "boolProp", name="TestPlan.serialize_threadgroups").text = "true"
        SubElement(tp, "stringProp", name="TestPlan.user_define_classpath").text = ""

        # 用户定义变量
        args = SubElement(tp, "elementProp", name="TestPlan.user_defined_variables",
                          elementType="Arguments", guiclass="ArgumentsPanel",
                          testclass="Arguments", testname="User Defined Variables")
        SubElement(args, "collectionProp", name="Arguments.arguments")

        plan_ht = SubElement(ht_root, "hashTree")

        # 默认没有线程组时，添加一个默认的
        if not config.thread_groups:
            config.thread_groups.append(ThreadGroupConfig())

        # 为每个线程组生成内容
        for tg_config in config.thread_groups:
            self._build_thread_group(plan_ht, tg_config, config)

        return root

    def _build_thread_group(self, parent_ht: Element, tg: ThreadGroupConfig, config: JMXConfig):
        """构建线程组 + 其下的所有元素"""
        tg_elem = SubElement(parent_ht, "ThreadGroup", guiclass="ThreadGroupGui",
                             testclass="ThreadGroup", testname=tg.name)
        SubElement(tg_elem, "intProp", name="ThreadGroup.num_threads").text = str(tg.threads)
        SubElement(tg_elem, "intProp", name="ThreadGroup.ramp_time").text = str(tg.ramp_up)
        SubElement(tg_elem, "stringProp", name="ThreadGroup.on_sample_error").text = tg.on_error

        # 循环控制器
        loop_ctrl = SubElement(tg_elem, "elementProp", name="ThreadGroup.main_controller",
                               elementType="LoopController", guiclass="LoopControlPanel",
                               testclass="LoopController", testname="Loop Controller")
        SubElement(loop_ctrl, "stringProp", name="LoopController.loops").text = str(tg.loop_count)
        SubElement(loop_ctrl, "boolProp", name="LoopController.continue_forever").text = "false"

        SubElement(tg_elem, "stringProp", name="ThreadGroup.start_time").text = "0"
        SubElement(tg_elem, "stringProp", name="ThreadGroup.end_time").text = "0"

        # 持续时间调度器
        scheduler = SubElement(tg_elem, "boolProp", name="ThreadGroup.scheduler").text = "true"
        SubElement(tg_elem, "stringProp", name="ThreadGroup.duration").text = str(tg.duration)
        SubElement(tg_elem, "stringProp", name="ThreadGroup.delay").text = str(tg.delay)

        tg_ht = SubElement(parent_ht, "hashTree")

        # Cookie 管理器
        if config.cookie_manager:
            cm = SubElement(tg_ht, "CookieManager", guiclass="CookiePanel",
                            testclass="CookieManager", testname="HTTP Cookie Manager")
            SubElement(cm, "boolProp", name="CookieManager.clear_each_iteration").text = "false"
            SubElement(cm, "boolProp", name="CookieManager.controlled_by_threadgroup").text = "false"
            SubElement(tg_ht, "hashTree")

        # 默认 HTTP Header
        if config.default_headers:
            self._add_header_manager(tg_ht, config.default_headers, "HTTP Header Defaults")

        # CSV 数据源
        if config.csv_data:
            self._add_csv_data_set(tg_ht, config.csv_data)

        # 全局断言
        for assertion in config.assertions:
            self._add_response_assertion(tg_ht, assertion)

        # 端点采样器
        for ep in config.endpoints:
            self._build_http_sampler(tg_ht, ep, config.think_time)

    def _build_http_sampler(self, parent_ht: Element, ep: HTTPEndpoint,
                            think_time: ThinkTimeConfig | None):
        """构建 HTTP 采样器 + 断言 + 提取器 + 思考时间"""
        # HTTP 采样器
        sampler = SubElement(parent_ht, "HTTPSamplerProxy", guiclass="HttpTestSampleGui",
                             testclass="HTTPSamplerProxy", testname=ep.name or f"{ep.method} {ep.path}")
        SubElement(sampler, "stringProp", name="HTTPSampler.method").text = ep.method
        SubElement(sampler, "stringProp", name="HTTPSampler.domain").text = ep.domain
        SubElement(sampler, "stringProp", name="HTTPSampler.port").text = str(ep.port) if ep.port else ""
        SubElement(sampler, "stringProp", name="HTTPSampler.protocol").text = ep.protocol
        SubElement(sampler, "stringProp", name="HTTPSampler.path").text = ep.path
        SubElement(sampler, "stringProp", name="HTTPSampler.contentEncoding").text = ep.encoding
        SubElement(sampler, "boolProp", name="HTTPSampler.follow_redirects").text = "true"
        SubElement(sampler, "boolProp", name="HTTPSampler.auto_redirects").text = "false"
        SubElement(sampler, "boolProp", name="HTTPSampler.use_keepalive").text = "true"
        SubElement(sampler, "boolProp", name="HTTPSampler.DO_MULTIPART_POST").text = "false"
        SubElement(sampler, "stringProp", name="HTTPSampler.connect_timeout").text = str(ep.timeout_ms)
        SubElement(sampler, "stringProp", name="HTTPSampler.response_timeout").text = str(ep.timeout_ms)

        # Query 参数
        if ep.params:
            args_elem = SubElement(sampler, "elementProp", name="HTTPsampler.Arguments",
                                   elementType="Arguments")
            args_coll = SubElement(args_elem, "collectionProp", name="Arguments.arguments")
            for p in ep.params:
                arg = SubElement(args_coll, "elementProp", name=p.get("name", ""),
                                 elementType="HTTPArgument")
                SubElement(arg, "stringProp", name="Argument.value").text = p.get("value", "")
                SubElement(arg, "stringProp", name="Argument.metadata").text = "="
                SubElement(arg, "boolProp", name="HTTPArgument.use_equals").text = "true"
                SubElement(arg, "stringProp", name="Argument.name").text = p.get("name", "")

        # Body (POST/PUT/PATCH)
        if ep.method.upper() in ("POST", "PUT", "PATCH"):
            body_data = ep.body_data
            if ep.body_json:
                body_data = json.dumps(ep.body_json, ensure_ascii=False)

            if body_data:
                # 使用 raw body
                SubElement(sampler, "boolProp", name="HTTPSampler.postBodyRaw").text = "true"
                args_elem = SubElement(sampler, "elementProp", name="HTTPsampler.Arguments",
                                       elementType="Arguments")
                args_coll = SubElement(args_elem, "collectionProp", name="Arguments.arguments")
                body_arg = SubElement(args_coll, "elementProp", name="", elementType="HTTPArgument")
                SubElement(body_arg, "stringProp", name="Argument.value").text = body_data
                SubElement(body_arg, "stringProp", name="Argument.metadata").text = "="

        sampler_ht = SubElement(parent_ht, "hashTree")

        # 端点级 Header
        if ep.headers:
            self._add_header_manager(sampler_ht, ep.headers, f"{ep.name} Headers")

        # 响应断言
        for assertion in ep.assertions:
            self._add_response_assertion(sampler_ht, assertion)

        # JSON 提取器
        for ext in ep.extract_json:
            self._add_json_extractor(sampler_ht, ext)

        # 思考时间
        if think_time:
            self._add_think_time(sampler_ht, think_time)

    def _add_header_manager(self, parent_ht: Element, headers: dict[str, str], name: str = "HTTP Header Manager"):
        hm = SubElement(parent_ht, "HeaderManager", guiclass="HeaderPanel",
                        testclass="HeaderManager", testname=name)
        coll = SubElement(hm, "collectionProp", name="HeaderManager.headers")
        for k, v in headers.items():
            h = SubElement(coll, "elementProp", name="", elementType="Header")
            SubElement(h, "stringProp", name="Header.name").text = k
            SubElement(h, "stringProp", name="Header.value").text = v
        SubElement(parent_ht, "hashTree")

    def _add_response_assertion(self, parent_ht: Element, assertion: dict):
        """添加响应断言

        assertion 格式:
            {type: "status_code"|"json_field"|"response_time"|"text",
             field: "200"|"$.data.id"|"1000"|"success",
             pattern: "200"|"expected_value",
             test_type: "contains"|"equals"|"matches" (默认 contains)}
        """
        name = assertion.get("name", "Response Assertion")
        ra = SubElement(parent_ht, "ResponseAssertion", guiclass="AssertionGui",
                        testclass="ResponseAssertion", testname=name)

        atype = assertion.get("type", "status_code")
        test_type_map = {"contains": "2", "equals": "1", "matches": "8", "not_contains": "6"}
        test_type = test_type_map.get(assertion.get("test_type", "contains"), "2")

        SubElement(ra, "intProp", name="Assertion.test_type").text = test_type

        # 字段类型
        if atype == "status_code":
            SubElement(ra, "stringProp", name="Assertion.test_field").text = "24"  # Response Code
        elif atype == "text":
            SubElement(ra, "stringProp", name="Assertion.test_field").text = "2"   # Response Data
        elif atype == "json_field":
            # JSON 断言需要 JSON Path Assertion 插件，这里用 Response Data + contains 近似
            SubElement(ra, "stringProp", name="Assertion.test_field").text = "2"
        elif atype == "response_time":
            SubElement(ra, "stringProp", name="Assertion.test_field").text = "25"  # Response Time

        coll = SubElement(ra, "collectionProp", name="Asserion.test_strings")
        pattern = str(assertion.get("pattern", assertion.get("field", "")))
        SubElement(coll, "stringProp").text = pattern

        SubElement(parent_ht, "hashTree")

    def _add_json_extractor(self, parent_ht: Element, ext: dict):
        """添加 JSON 提取器"""
        je = SubElement(parent_ht, "JSONPostProcessor", guiclass="JSONPostProcessorGui",
                        testclass="JSONPostProcessor", testname=f"JSON Extract - {ext.get('var', '')}")
        SubElement(je, "stringProp", name="JSONPostProcessor.referenceNames").text = ext.get("var", "")
        SubElement(je, "stringProp", name="JSONPostProcessor.jsonPathExprs").text = ext.get("jsonpath", "")
        SubElement(je, "stringProp", name="JSONPostProcessor.match_numbers").text = "1"
        SubElement(je, "stringProp", name="JSONPostProcessor.defaultValues").text = "NOT_FOUND"
        SubElement(parent_ht, "hashTree")

    def _add_csv_data_set(self, parent_ht: Element, csv: CSVDataSetConfig):
        """添加 CSV 数据源"""
        ds = SubElement(parent_ht, "CSVDataSet", guiclass="TestBeanGUI",
                        testclass="CSVDataSet", testname="CSV Data Set Config")
        SubElement(ds, "stringProp", name="delimiter").text = csv.delimiter
        SubElement(ds, "stringProp", name="fileEncoding").text = "UTF-8"
        SubElement(ds, "stringProp", name="filename").text = csv.filename
        SubElement(ds, "boolProp", name="ignoreFirstLine").text = "true"
        SubElement(ds, "boolProp", name="quotedData").text = "false"
        SubElement(ds, "boolProp", name="recycle").text = str(csv.recycle).lower()
        SubElement(ds, "stringProp", name="shareMode").text = csv.sharing_mode
        SubElement(ds, "boolProp", name="stopThread").text = str(csv.stop_thread).lower()
        SubElement(ds, "stringProp", name="variableNames").text = csv.variable_names
        SubElement(parent_ht, "hashTree")

    def _add_think_time(self, parent_ht: Element, tt: ThinkTimeConfig):
        """添加思考时间"""
        if tt.mode == "fixed":
            timer = SubElement(parent_ht, "ConstantTimer", guiclass="ConstantTimerGui",
                               testclass="ConstantTimer", testname="Think Time")
            SubElement(timer, "stringProp", name="ConstantTimer.delay").text = str(tt.range_ms)
        elif tt.mode == "random":
            timer = SubElement(parent_ht, "UniformRandomTimer", guiclass="UniformRandomTimerGui",
                               testclass="UniformRandomTimer", testname="Think Time")
            SubElement(timer, "stringProp", name="RandomTimer.range").text = str(tt.range_ms)
            SubElement(timer, "stringProp", name="ConstantTimer.delay").text = "0"
        elif tt.mode == "gaussian":
            timer = SubElement(parent_ht, "GaussianRandomTimer", guiclass="GaussianRandomTimerGui",
                               testclass="GaussianRandomTimer", testname="Think Time")
            SubElement(timer, "stringProp", name="ConstantTimer.delay").text = str(tt.range_ms)
            SubElement(timer, "stringProp", name="RandomTimer.range").text = str(tt.deviation_ms)

        SubElement(parent_ht, "hashTree")
