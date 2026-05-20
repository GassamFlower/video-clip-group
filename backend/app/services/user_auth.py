"""
用户认证模块 — 注册 / 登录 / Token 鉴权。

MVP 设计：
- SQLite 持久化存储（零依赖）
- 密码使用 hashlib.sha256 简单哈希（生产应换 bcrypt/argon2）
- Token 使用 secrets.token_hex 简单方案（生产应换 JWT）
"""
from __future__ import annotations

import hashlib
import os
import secrets
import sqlite3
import threading
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional

_remember_tokens: dict[str, datetime] = {}
TOKEN_EXPIRE_DAYS = 30


def _hash_password(password: str) -> str:
    """密码哈希（MVP 使用 SHA-256 + salt）。"""
    salt = "VideoClipGroup@2026"
    return hashlib.sha256((password + salt).encode()).hexdigest()


class UserStore:
    """基于 SQLite 的用户存储。"""

    def __init__(self, db_path: str = "data/users.db"):
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self._db_path = db_path
        self._local = threading.local()
        self._init_tables()

    @property
    def _conn(self) -> sqlite3.Connection:
        if not hasattr(self._local, "conn"):
            self._local.conn = sqlite3.connect(self._db_path)
            self._local.conn.row_factory = sqlite3.Row
        return self._local.conn

    def _init_tables(self) -> None:
        conn = sqlite3.connect(self._db_path)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                email       TEXT NOT NULL UNIQUE,
                nickname    TEXT NOT NULL DEFAULT '',
                password    TEXT NOT NULL,
                created_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS tokens (
                token       TEXT PRIMARY KEY,
                user_id     INTEGER NOT NULL,
                expires_at  TIMESTAMP NOT NULL,
                created_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users(id)
            )
        """)
        conn.commit()
        conn.close()

    # ── 用户管理 ────────────────────────────────────────────

    def register(self, email: str, password: str, nickname: str = "") -> Dict[str, Any]:
        """注册新用户。返回用户信息（不含密码）。"""
        hashed = _hash_password(password)
        try:
            cursor = self._conn.execute(
                "INSERT INTO users (email, password, nickname) VALUES (?, ?, ?)",
                (email.strip().lower(), hashed, nickname.strip() or email.split("@")[0]),
            )
            self._conn.commit()
            return {"id": cursor.lastrowid, "email": email.strip().lower(), "nickname": nickname.strip() or email.split("@")[0]}
        except sqlite3.IntegrityError:
            raise ValueError("该邮箱已被注册")

    def login(self, email: str, password: str) -> Dict[str, Any]:
        """登录验证。成功返回用户信息 + token。"""
        hashed = _hash_password(password)
        row = self._conn.execute(
            "SELECT * FROM users WHERE email = ? AND password = ?",
            (email.strip().lower(), hashed),
        ).fetchone()
        if not row:
            raise ValueError("邮箱或密码错误")

        user = dict(row)
        token = secrets.token_hex(32)
        expires = (datetime.utcnow() + timedelta(days=TOKEN_EXPIRE_DAYS)).isoformat()
        self._conn.execute(
            "INSERT INTO tokens (token, user_id, expires_at) VALUES (?, ?, ?)",
            (token, user["id"], expires),
        )
        self._conn.commit()
        return {"user": {"id": user["id"], "email": user["email"], "nickname": user["nickname"]}, "token": token}

    def verify_token(self, token: str) -> Optional[Dict[str, Any]]:
        """验证 token，返回用户信息。"""
        row = self._conn.execute(
            "SELECT u.id, u.email, u.nickname FROM tokens t "
            "JOIN users u ON t.user_id = u.id "
            "WHERE t.token = ? AND t.expires_at > datetime('now')",
            (token,),
        ).fetchone()
        return dict(row) if row else None

    def get_user_by_id(self, user_id: int) -> Optional[Dict[str, Any]]:
        row = self._conn.execute(
            "SELECT id, email, nickname, created_at FROM users WHERE id = ?", (user_id,)
        ).fetchone()
        return dict(row) if row else None

    def logout(self, token: str) -> None:
        self._conn.execute("DELETE FROM tokens WHERE token = ?", (token,))
        self._conn.commit()


# 模块级单例
user_store = UserStore()
