"""
S1.1 - 配置解析器
=================
解析YAML项目配置，提取项目信息、目标、技术栈、工具、认证和评估权重配置
"""

from dataclasses import dataclass, field
from typing import Optional
from pathlib import Path

try:
    import yaml
except ImportError:
    yaml = None  # 延迟到运行时检测


@dataclass
class TargetConfig:
    """目标系统配置"""
    base_url: str = ""
    frontend_url: str = ""  # 前端地址
    api_doc_url: str = ""
    api_doc_type: str = "openapi"  # openapi / swagger / apifox
    ssh_host: Optional[str] = None
    ssh_port: int = 22


@dataclass
class TechStack:
    """技术栈配置"""
    frontend: str = ""       # e.g. "vue3"
    backend: str = ""        # e.g. "springboot"
    database: str = ""       # e.g. "mysql"
    api_style: str = "rest"  # rest / graphql / grpc


@dataclass
class ToolConfig:
    """测试工具配置"""
    ui_tool: str = "playwright"      # playwright / selenium
    api_tool: str = "httpx"          # httpx / requests
    perf_tool: str = "jmeter"        # jmeter / locust / k6
    security_tool: str = "zap"       # zap / burp
    jmeter_path: Optional[str] = None
    zap_path: Optional[str] = None


@dataclass
class AuthConfig:
    """认证配置"""
    method: str = "token"  # token / oauth2 / basic / cookie
    login_url: str = ""
    username: str = ""
    password: str = ""
    token_path: str = ""   # 响应中token的JSON路径
    roles: list = field(default_factory=list)  # 多角色配置


@dataclass
class EvaluationWeights:
    """
    评估权重配置
    优先级：手动配置 > 项目类型预设 > 默认值(55/25/10/10)
    """
    functional: float = 0.55
    api: float = 0.25
    performance: float = 0.10
    security: float = 0.10

    # 项目类型预设
    PRESETS = {
        "internal":   {"functional": 0.55, "api": 0.25, "performance": 0.10, "security": 0.10},
        "external":   {"functional": 0.30, "api": 0.20, "performance": 0.25, "security": 0.25},
        "saas":       {"functional": 0.25, "api": 0.15, "performance": 0.30, "security": 0.30},
        "financial":  {"functional": 0.25, "api": 0.15, "performance": 0.20, "security": 0.40},
    }

    def validate(self) -> bool:
        """校验权重和为1（允许浮点误差）"""
        total = self.functional + self.api + self.performance + self.security
        return abs(total - 1.0) < 0.01

    @classmethod
    def from_preset(cls, project_type: str) -> "EvaluationWeights":
        """根据项目类型创建预设权重"""
        preset = cls.PRESETS.get(project_type, cls.PRESETS["internal"])
        return cls(**preset)

    def to_dict(self) -> dict:
        return {
            "functional": self.functional,
            "api": self.api,
            "performance": self.performance,
            "security": self.security,
        }


@dataclass
class ProjectConfig:
    """项目完整配置"""
    project_name: str = ""
    project_type: str = "internal"  # internal / external / saas / financial
    version: str = "1.0.0"
    target: TargetConfig = field(default_factory=TargetConfig)
    tech_stack: TechStack = field(default_factory=TechStack)
    tools: ToolConfig = field(default_factory=ToolConfig)
    auth: AuthConfig = field(default_factory=AuthConfig)
    evaluation_weights: EvaluationWeights = field(default_factory=EvaluationWeights)


class ConfigParser:
    """
    S1.1 配置解析器
    解析YAML配置文件，构建ProjectConfig对象
    """

    def __init__(self):
        self.config: Optional[ProjectConfig] = None

    def parse(self, config_path: str) -> ProjectConfig:
        """
        解析YAML配置文件

        Args:
            config_path: YAML配置文件路径

        Returns:
            ProjectConfig: 解析后的项目配置对象

        Raises:
            FileNotFoundError: 配置文件不存在
            ValueError: 配置格式错误或权重校验失败
        """
        path = Path(config_path)
        if not path.exists():
            raise FileNotFoundError(f"配置文件不存在: {config_path}")

        if yaml is None:
            raise ImportError("需要安装PyYAML: pip install pyyaml")

        with open(path, "r", encoding="utf-8") as f:
            raw = yaml.safe_load(f)

        if not raw or not isinstance(raw, dict):
            raise ValueError("配置文件格式错误：必须为YAML字典")

        # 启动验证：关键字段存在性检查
        missing = []
        for key in ("project_name", "project_type", "target"):
            if key not in raw:
                missing.append(key)
        if missing:
            raise ValueError(f"配置文件缺少必需字段: {', '.join(missing)}")
        
        # target 子字段校验
        target_raw = raw.get("target", {})
        if not target_raw.get("base_url"):
            raise ValueError("配置文件缺少 target.base_url（目标系统后端地址）")

        self.config = self._build_config(raw)
        return self.config

    def parse_from_dict(self, raw: dict) -> ProjectConfig:
        """从字典直接构建配置（用于程序化调用）"""
        self.config = self._build_config(raw)
        return self.config

    def _build_config(self, raw: dict) -> ProjectConfig:
        """构建ProjectConfig对象"""
        # 解析target
        target_raw = raw.get("target", {})
        target = TargetConfig(
            base_url=target_raw.get("base_url", ""),
            frontend_url=target_raw.get("frontend_url", ""),
            api_doc_url=target_raw.get("api_doc_url", ""),
            api_doc_type=target_raw.get("api_doc_type", "openapi"),
            ssh_host=target_raw.get("ssh_host"),
            ssh_port=target_raw.get("ssh_port", 22),
        )

        # 解析tech_stack
        ts_raw = raw.get("tech_stack", {})
        tech_stack = TechStack(
            frontend=ts_raw.get("frontend", ""),
            backend=ts_raw.get("backend", ""),
            database=ts_raw.get("database", ""),
            api_style=ts_raw.get("api_style", "rest"),
        )

        # 解析tools
        tools_raw = raw.get("tools", {})
        tools = ToolConfig(
            ui_tool=tools_raw.get("ui_tool", "playwright"),
            api_tool=tools_raw.get("api_tool", "httpx"),
            perf_tool=tools_raw.get("perf_tool", "jmeter"),
            security_tool=tools_raw.get("security_tool", "zap"),
            jmeter_path=tools_raw.get("jmeter_path"),
            zap_path=tools_raw.get("zap_path"),
        )

        # 解析auth
        auth_raw = raw.get("auth", {})
        auth = AuthConfig(
            method=auth_raw.get("method", "token"),
            login_url=auth_raw.get("login_url", ""),
            username=auth_raw.get("username", ""),
            password=auth_raw.get("password", ""),
            token_path=auth_raw.get("token_path", ""),
            roles=auth_raw.get("roles", []),
        )

        # 解析evaluation_weights（优先使用手动配置，否则用项目类型预设）
        project_type = raw.get("project_type", "internal")
        ew_raw = raw.get("evaluation_weights", {})
        if ew_raw:
            weights = EvaluationWeights(**ew_raw)
        else:
            weights = EvaluationWeights.from_preset(project_type)

        if not weights.validate():
            raise ValueError(
                f"评估权重之和必须为1.0，当前: "
                f"功能={weights.functional}, 接口={weights.api}, "
                f"性能={weights.performance}, 安全={weights.security}"
            )

        return ProjectConfig(
            project_name=raw.get("project_name", "unnamed_project"),
            project_type=project_type,
            version=raw.get("version", "1.0.0"),
            target=target,
            tech_stack=tech_stack,
            tools=tools,
            auth=auth,
            evaluation_weights=weights,
        )
