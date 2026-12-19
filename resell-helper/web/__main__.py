"""python -m web  → 웹 서버 실행 (HOST, PORT 환경변수로 주소 변경)"""
import os

import uvicorn

if __name__ == "__main__":
    uvicorn.run("web.main:app", host=os.getenv("HOST", "127.0.0.1"), port=int(os.getenv("PORT", "8000")),
                workers=1, proxy_headers=True)
