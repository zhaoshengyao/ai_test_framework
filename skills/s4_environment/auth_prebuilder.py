"""
S4.2 - 认证预构建器
====================
S4阶段预登录获取各角色Token，构建AuthSessionPool供S6/S8复用
"""

from dataclasses import dataclass, field
from typing import Optional
from enum import Enum


class AuthStatus(Enum):
    SUCCESS = "success"
    FAILED = "failed"
    EXPIRED = "expired"
    NOT_ATTEMPTED = "not_attempted"


@dataclass
class AuthSession:
    """认证会话"""
    role: str                  # 角色名称
    token: str = ""            # 认证令牌
    token_type: str = "Bearer" # 令牌类型
    expires_at: float = 0      # 过期时间戳
    status: AuthStatus = AuthStatus.NOT_ATTEMPTED
    headers: dict = field(default_factory=dict)  # 认证请求头
    cookies: dict = field(default_factory=dict)   # Cookie
    error_message: str = ""


@dataclass
class AuthSessionPool:
    """认证会话池"""
    sessions: dict = field(default_factory=dict)  # role → AuthSession
    primary_role: str = ""     # 主角色
    token_refresh_buffer: int = 300  # 提前刷新时间(秒)


class AuthPrebuilder:
    """
    S4.2 认证预构建器
    在S4阶段预登录获取各角色Token，供后续S6/S8复用
    """

    def __init__(self):
        self.pool = AuthSessionPool()

    def build_sessions(
        self,
        login_url: str,
        roles: list[dict],
        method: str = "token",
        token_path: str = "",
    ) -> AuthSessionPool:
        """
        预构建所有角色的认证会话

        Args:
            login_url: 登录接口URL
            roles: 角色配置列表 [{"role": "admin", "username": "...", "password": "..."}]
            method: 认证方式 token/oauth2/basic/cookie
            token_path: 响应中token的JSON路径

        Returns:
            AuthSessionPool 认证会话池
        """
        for role_config in roles:
            role_name = role_config.get("role", "default")
            session = self._authenticate(
                login_url=login_url,
                username=role_config.get("username", ""),
                password=role_config.get("password", ""),
                method=method,
                token_path=token_path,
                role=role_name,
            )
            session.role = role_name
            self.pool.sessions[role_name] = session

        # 设置主角色（第一个角色）
        if self.pool.sessions:
            self.pool.primary_role = list(self.pool.sessions.keys())[0]

        return self.pool

    def get_session(self, role: str = "") -> Optional[AuthSession]:
        """获取指定角色的认证会话"""
        if not role:
            role = self.pool.primary_role
        return self.pool.sessions.get(role)

    def get_auth_headers(self, role: str = "") -> dict:
        """获取认证请求头"""
        session = self.get_session(role)
        if session and session.status == AuthStatus.SUCCESS:
            return {**session.headers, "Authorization": f"{session.token_type} {session.token}"}
        return {}

    def check_and_refresh(self) -> dict:
        """
        检查所有会话状态，过期则自动续签

        Returns:
            刷新结果 {"refreshed": [...], "failed": [...]}
        """
        import time
        result = {"refreshed": [], "failed": []}

        for role, session in self.pool.sessions.items():
            if session.status != AuthStatus.SUCCESS:
                continue
            # 检查是否即将过期
            if session.expires_at > 0 and time.time() > (session.expires_at - self.pool.token_refresh_buffer):
                # TODO: 自动续签
                result["failed"].append(role)

        return result

    def _authenticate(self, login_url, username, password, method, token_path, role="default") -> AuthSession:
        """执行认证"""
        # TODO: 实际HTTP认证请求
        return AuthSession(
            role=role,
            status=AuthStatus.NOT_ATTEMPTED,
            error_message="认证功能待实现，需安装httpx",
        )
