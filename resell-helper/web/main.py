"""리셀 도우미 웹 서버 (FastAPI).

로컬 실행:   uvicorn web.main:app --reload
서버 실행:   uvicorn web.main:app --host 0.0.0.0 --port 8000 --workers 1 --proxy-headers
             (진행 상황·감시 작업을 메모리에 두므로 workers는 반드시 1)
"""
from __future__ import annotations

import logging
import os
import secrets
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

from core import db
from core.watcher import watch_service
from web import auth
from web.routes import api, pages

log = logging.getLogger("resell")
BASE = Path(__file__).resolve().parent
PUBLIC_PATHS = ("/login", "/static/", "/manifest.webmanifest", "/healthz")


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.init_db()
    if not auth.password():
        log.warning("APP_PASSWORD가 없어 이 컴퓨터(localhost)에서만 접속할 수 있습니다.")
    watch_service.start()   # 원본 매물 감시 (RESELL_WATCHER=0이면 끔)
    yield
    watch_service.stop()


app = FastAPI(title="리셀 도우미", lifespan=lifespan, docs_url=None, redoc_url=None)


@app.middleware("http")
async def login_gate(request: Request, call_next):
    path = request.url.path
    if path.startswith(PUBLIC_PATHS) or auth.is_allowed(request):
        return await call_next(request)
    if path.startswith("/api/"):
        return JSONResponse({"detail": "로그인이 필요합니다"}, status_code=401)
    return RedirectResponse("/login", status_code=303)


# 미들웨어는 나중에 추가한 것이 바깥쪽 → 세션이 login_gate보다 먼저 풀려야 한다.
app.add_middleware(
    SessionMiddleware,
    secret_key=os.getenv("SECRET_KEY") or secrets.token_urlsafe(32),
    session_cookie="resell_session",
    max_age=60 * 60 * 24 * 30,
    same_site="lax",
    https_only=os.getenv("COOKIE_SECURE", "0") == "1",
)

app.mount("/static", StaticFiles(directory=BASE / "static"), name="static")
app.include_router(api.router)
app.include_router(pages.router)


@app.get("/healthz")
def healthz():
    return {"ok": True}


@app.get("/manifest.webmanifest")
def manifest():
    return JSONResponse({
        "name": "리셀 도우미", "short_name": "리셀", "start_url": "/", "display": "standalone",
        "background_color": "#f6f7f9", "theme_color": "#1f6feb",
        "icons": [{"src": "/static/icon.svg", "sizes": "any", "type": "image/svg+xml"}],
    }, media_type="application/manifest+json")
