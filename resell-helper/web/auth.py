"""비밀번호 하나로 하는 간단한 로그인.

- APP_PASSWORD가 있으면: 로그인해야 모든 화면·API를 쓸 수 있다.
- APP_PASSWORD가 없으면: 이 컴퓨터(127.0.0.1)에서 온 요청만 허용한다.
- 로그인 실패 5회 → 그 IP는 10분간 잠금.
"""
from __future__ import annotations

import hmac
import os
import time

from fastapi import Request

LOCAL_HOSTS = {"127.0.0.1", "::1", "localhost", "testclient"}
MAX_FAILS, LOCK_SEC = 5, 600
_fails: dict[str, list[float]] = {}


def password() -> str:
    return os.getenv("APP_PASSWORD", "")


def client_ip(request: Request) -> str:
    return request.client.host if request.client else "?"


def is_allowed(request: Request) -> bool:
    if not password():
        return client_ip(request) in LOCAL_HOSTS
    return bool(request.session.get("auth"))


def is_locked(ip: str) -> bool:
    now = time.time()
    recent = [t for t in _fails.get(ip, []) if now - t < LOCK_SEC]
    _fails[ip] = recent
    return len(recent) >= MAX_FAILS


def check_login(request: Request, given: str) -> bool:
    ip = client_ip(request)
    if is_locked(ip):
        return False
    if password() and hmac.compare_digest(given.encode(), password().encode()):
        _fails.pop(ip, None)
        request.session["auth"] = True
        return True
    _fails.setdefault(ip, []).append(time.time())
    return False
