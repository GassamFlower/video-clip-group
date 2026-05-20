"""
用户认证 API 路由 — 注册 / 登录 / 登出 / 当前用户信息。
"""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from app.services.user_auth import user_store

router = APIRouter(tags=["auth"])


# ════════════════════════════════════════════════════════════
#  请求 / 响应模型
# ════════════════════════════════════════════════════════════


class RegisterRequest(BaseModel):
    email: str
    password: str
    nickname: str = ""


class LoginRequest(BaseModel):
    email: str
    password: str


# ════════════════════════════════════════════════════════════
#  API 路由
# ════════════════════════════════════════════════════════════


@router.post("/api/auth/register")
def register(payload: RegisterRequest):
    """注册新用户。"""
    if not payload.email or "@" not in payload.email:
        raise HTTPException(status_code=400, detail="请输入有效的邮箱地址")
    if len(payload.password) < 6:
        raise HTTPException(status_code=400, detail="密码至少 6 位")
    try:
        result = user_store.register(
            email=payload.email,
            password=payload.password,
            nickname=payload.nickname,
        )
        return {"success": True, "message": "注册成功", "user": result}
    except ValueError as e:
        raise HTTPException(status_code=409, detail=str(e))


@router.post("/api/auth/login")
def login(payload: LoginRequest):
    """用户登录，返回 token。"""
    if not payload.email or not payload.password:
        raise HTTPException(status_code=400, detail="请输入邮箱和密码")
    try:
        result = user_store.login(email=payload.email, password=payload.password)
        return {"success": True, "message": "登录成功", **result}
    except ValueError as e:
        raise HTTPException(status_code=401, detail=str(e))


@router.post("/api/auth/logout")
def logout(request: Request):
    """登出（使 token 失效）。"""
    token = _get_token(request)
    if token:
        user_store.logout(token)
    return {"success": True, "message": "已退出登录"}


@router.get("/api/auth/me")
def me(request: Request):
    """获取当前登录用户信息。"""
    token = _get_token(request)
    user = user_store.verify_token(token) if token else None
    if not user:
        raise HTTPException(status_code=401, detail="未登录")
    return {"success": True, "user": user}


# ════════════════════════════════════════════════════════════
#  工具函数
# ════════════════════════════════════════════════════════════


def _get_token(request: Request) -> Optional[str]:
    """从请求头中提取 token。"""
    auth = request.headers.get("Authorization", "")
    if auth.startswith("Bearer "):
        return auth[7:]
    return request.headers.get("X-Auth-Token", None)


def require_auth(request: Request):
    """依赖注入：要求登录，否则抛出 401。"""
    token = _get_token(request)
    user = user_store.verify_token(token) if token else None
    if not user:
        raise HTTPException(status_code=401, detail="请先登录")
    request.state.current_user = user
    return user
