"""번개장터 수집기.

2026-12 기준 웹(m.bunjang.co.kr)이 쓰는 내부 요청을 그대로 재현한다.
- 검색: GET https://api.bunjang.co.kr/api/search/v8/web/search
    q, order(date|score|price_asc|price_desc), policyKey=mw.product.keyword, size=60, cursor
    status=SOLD_OUT 을 붙이면 판매완료 매물도 섞여 나온다(시세 계산용).
    응답: data.responses.mainGrid.searchResponse.{data[], cursor, totalCount}
- 상세: GET https://api.bunjang.co.kr/api/pms/v3/products-detail/{pid}?viewerUid=-1
    data.product.saleStatus = SELLING | RESERVED | SOLD_OUT
    삭제: 400 errorCode=ERR_DELETED_PRODUCT / 판매자가 숨김: 403 errorCode=ERR_NOT_HIDDEN_PRODUCT_OWNER

※ 사이트 구조가 바뀌면 0건이 나온다. 그때는 이 파일만 고치면 된다.

실행: python -m collectors.bunjang "에어팟 3세대" [--pages 3]
"""
from __future__ import annotations

import argparse

from collectors.base import Collector, Listing
from collectors.http import PoliteClient
from core.config import settings

API = "https://api.bunjang.co.kr/api"
SEARCH_URL = f"{API}/search/v8/web/search"
DETAIL_URL = f"{API}/pms/v3/products-detail/{{pid}}"
PRODUCT_URL = "https://m.bunjang.co.kr/products/{pid}"

STATUS_MAP = {
    "SELLING": "판매중",
    "RESERVED": "예약중",
    "SOLD_OUT": "판매완료",
    "DELETED": "삭제됨",
}


def parse_search(payload: dict, keyword: str) -> tuple[list[Listing], str | None, int | None]:
    """검색 응답 → (매물 목록, 다음 cursor, 전체 건수). 광고·외부광고는 뺀다."""
    sr = (
        payload.get("data", {}).get("responses", {}).get("mainGrid", {}).get("searchResponse")
        or {}
    )
    out: list[Listing] = []
    for it in sr.get("data") or []:
        if it.get("type") != "PRODUCT" or it.get("ad") or not it.get("pid"):
            continue
        price = it.get("price")
        if not isinstance(price, int) or price <= 0:
            continue
        pid = str(it["pid"])
        out.append(
            Listing(
                source="bunjang",
                source_id=pid,
                keyword=keyword,
                title=str(it.get("name", "")).strip(),
                price=price,
                url=PRODUCT_URL.format(pid=pid),
                status=STATUS_MAP.get(it.get("status", ""), "판매중"),
                posted_at=it.get("updatedAt"),  # 끌올하면 갱신되는 시각
            )
        )
    return out, sr.get("cursor"), sr.get("totalCount")


# 상세 조회에서 '살 수 없는 매물'을 뜻하는 오류 코드 (403/400으로 와도 차단이 아님)
UNAVAILABLE_CODES = ("ERR_DELETED_PRODUCT", "ERR_NOT_HIDDEN_PRODUCT_OWNER")


def parse_detail(payload: dict) -> dict:
    if payload.get("errorCode") in UNAVAILABLE_CODES:  # 삭제됨 또는 판매자가 숨김
        return {"status": "삭제됨"}
    p = payload.get("data", {}).get("product") or {}
    if not p:
        return {"status": "삭제됨"}
    location = None
    for t in p.get("trades") or []:
        if t.get("title") == "직거래 희망 장소":
            location = ((t.get("content") or {}).get("main") or {}).get("text")
    return {
        "status": STATUS_MAP.get(p.get("saleStatus", ""), "판매중"),
        "title": p.get("name"),
        "price": p.get("price"),
        "description": (p.get("description") or "").strip() or None,
        "condition": p.get("condition"),  # NEW / LIKE_NEW / LIGHTLY_USED / HEAVILY_USED ...
        "location": location,
    }


class BunjangCollector(Collector):
    name = "bunjang"

    def __init__(self, client: PoliteClient | None = None):
        self.http = client or PoliteClient("번개장터")
        self.default_pages = int(settings().get("collector", {}).get("bunjang_pages", 3))

    def search(self, keyword: str, *, include_sold: bool = True, limit: int | None = None,
               pages: int | None = None, order: str = "date") -> list[Listing]:
        pages = pages or self.default_pages
        params = {"q": keyword, "order": order, "policyKey": "mw.product.keyword", "size": 60}
        if include_sold:
            params["status"] = "SOLD_OUT"
        seen: dict[str, Listing] = {}
        cursor = None
        for _ in range(pages):
            r = self.http.get(SEARCH_URL, {**params, **({"cursor": cursor} if cursor else {})})
            items, cursor, _total = parse_search(r.json(), keyword)
            for it in items:
                seen.setdefault(it.source_id, it)
            if not items or not cursor or (limit and len(seen) >= limit):
                break
        result = list(seen.values())
        return result[:limit] if limit else result

    def get_detail(self, source_id: str) -> dict:
        r = self.http.get(DETAIL_URL.format(pid=source_id), {"viewerUid": -1}, ok_codes=(400, 404),
                          ok_error_codes=UNAVAILABLE_CODES)
        try:
            return parse_detail(r.json())
        except ValueError:
            return {"status": "삭제됨"} if r.status_code == 404 else {}

    def get_status(self, source_id: str) -> str:
        return self.get_detail(source_id).get("status", "판매중")


def main() -> None:
    from collections import Counter

    from core import db

    ap = argparse.ArgumentParser(description="번개장터 키워드 수집 → DB 저장")
    ap.add_argument("keyword")
    ap.add_argument("--pages", type=int, default=None)
    args = ap.parse_args()

    col = BunjangCollector()
    items = col.search(args.keyword, pages=args.pages)
    path = db.init_db()
    with db.session(path) as conn:
        for it in items:
            db.upsert_listing(conn, it.as_dict())
        n = conn.execute("SELECT COUNT(*) FROM listings WHERE source='bunjang' AND keyword=?",
                         (args.keyword,)).fetchone()[0]
    print(f"[{args.keyword}] 이번 수집 {len(items)}건 {dict(Counter(i.status for i in items))}")
    print(f"DB 누적 {n}건 → {path}")
    for it in items[:5]:
        print(f"  {it.price:>9,}원  {it.status}  {it.title[:40]}  {it.url}")


if __name__ == "__main__":
    main()
