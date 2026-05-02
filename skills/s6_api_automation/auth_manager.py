"""
S6.4 - 鉴权管理器
==================
管理认证会话，复用S4预构建的AuthSessionPool
"""

from dataclasses import dataclass
from typing import Optional


class AuthManager:
    """
    S6.4 鉴权管理器
    复用S4预构建的认证会话，管理请求中的鉴权信息
    """

    def __init__(self, auth_pool=None):
        """
        Args:
            auth_pool: S4.2预构建的AuthSessionPool
        """
        self._pool = auth_pool

    def get_headers(self, role: str = "") -> dict:
        """获取指定角色的认证请求头"""
        if not self._pool:
            return {}

        session = self._pool.sessions.get(role or self._pool.primary_role)
        if session and hasattr(session, 'token') and session.token:
            token_type = getattr(session, 'token_type', 'Bearer')
            return {"Authorization": f"{token_type} {session.token}"}
        return {}

    def get_cookies(self, role: str = "") -> dict:
        """获取指定角色的Cookie"""
        if not self._pool:
            return {}

        session = self._pool.sessions.get(role or self._pool.primary_role)
        if session:
            return getattr(session, 'cookies', {})
        return {}

    def inject_auth(self, request, role: str = "") -> dict:
        """将认证信息注入请求"""
        headers = self.get_headers(role)
        cookies = self.get_cookies(role)
        return {"headers": headers, "cookies": cookies}

    def check_auth_valid(self, role: str = "") -> bool:
        """检查认证是否有效"""
        if not self._pool:
            return False
        session = self._pool.sessions.get(role or self._pool.primary_role)
        if session:
            status = getattr(session, 'status', None)
            return str(status) in ["success", "Success"]
        return False
