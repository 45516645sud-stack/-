from fastapi import HTTPException, Request

from web.auth import is_allowed


def require_login(request: Request) -> None:
    if not is_allowed(request):
        raise HTTPException(401, "로그인이 필요합니다")
