"""수집기 공통 HTTP 요청: 랜덤 대기, 재시도(최대 2회), 차단 징후 감지."""
from __future__ import annotations

import random
import time

import httpx

from collectors.base import BlockedError
from core.config import settings

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)


class PoliteClient:
    def __init__(self, site: str, headers: dict | None = None):
        cfg = settings().get("collector", {})
        self.site = site
        self.delay = (float(cfg.get("delay_min_sec", 1.0)), float(cfg.get("delay_max_sec", 3.0)))
        self.max_retries = int(cfg.get("max_retries", 2))
        self.block_codes = set(cfg.get("stop_on_status", [403, 429]))
        self.client = httpx.Client(
            headers={"User-Agent": USER_AGENT, "Accept": "application/json", **(headers or {})},
            timeout=20,
            follow_redirects=True,
        )
        self._last = 0.0

    def _wait(self) -> None:
        gap = random.uniform(*self.delay)
        remain = self._last + gap - time.monotonic()
        if remain > 0:
            time.sleep(remain)
        self._last = time.monotonic()

    def get(self, url: str, params: dict | None = None, *, ok_codes: tuple[int, ...] = (),
            ok_error_codes: tuple[str, ...] = ()) -> httpx.Response:
        """GET 요청. 403/429면 BlockedError. ok_codes에 든 4xx는 그대로 돌려준다.
        ok_error_codes: 403이어도 응답 JSON의 errorCode가 이 중 하나면 차단이 아니라 정상 응답으로 본다
        (예: 판매자가 숨긴 상품)."""
        last_exc: Exception | None = None
        for attempt in range(self.max_retries + 1):
            self._wait()
            try:
                r = self.client.get(url, params=params)
            except httpx.HTTPError as e:  # 네트워크 오류 → 재시도
                last_exc = e
                continue
            if r.status_code in self.block_codes:
                if ok_error_codes and self._error_code(r) in ok_error_codes:
                    return r
                raise BlockedError(f"{self.site}: HTTP {r.status_code} — 차단 징후, 수집을 멈춥니다")
            if r.status_code < 400 or r.status_code in ok_codes:
                return r
            last_exc = httpx.HTTPStatusError(f"HTTP {r.status_code}", request=r.request, response=r)
            if r.status_code < 500:  # 4xx는 재시도해도 같으므로 바로 실패
                break
        raise RuntimeError(f"{self.site}: 요청 실패 ({url}) — {last_exc}")

    @staticmethod
    def _error_code(r: httpx.Response) -> str | None:
        try:
            data = r.json()
        except ValueError:
            return None
        return data.get("errorCode") if isinstance(data, dict) else None

    def close(self) -> None:
        self.client.close()
