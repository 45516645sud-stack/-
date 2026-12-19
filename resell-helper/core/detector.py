"""저평가 매물 선별.

조건: 판매중 + 키워드 규칙에 맞는 제목 + 예상 순이익 ≥ 최소 순이익.
구매가 < 시세 × scam_ratio 이면 '사기·미끼 의심' 표시.
결과는 deals 테이블에 저장(이미 있으면 시세·순이익만 갱신, 알림 기록은 유지).

실행: python -m core.detector   → 시세 갱신 후 후보 매물 출력
"""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass

from core.config import settings
from core.keywords import KeywordRule, load_rules
from core.pricing import expected_profit, site_costs


@dataclass
class Deal:
    listing_id: int
    keyword: str
    source: str
    title: str
    price: int
    url: str
    location: str | None
    market_price: int
    basis: str
    expected_profit: int
    scam_suspect: bool
    local_profit: int | None = None   # 직거래(택배비 0) 시 순이익 — 당근 인천 매물


def find_deals(conn: sqlite3.Connection, rules: list[KeywordRule] | None = None,
               cfg: dict | None = None) -> list[Deal]:
    cfg = cfg or settings()
    min_profit = int(cfg.get("profit", {}).get("min_profit", 10000))
    scam_ratio = float(cfg.get("profit", {}).get("scam_ratio", 0.40))
    deals: list[Deal] = []
    for rule in rules if rules is not None else load_rules():
        stat = conn.execute("SELECT * FROM price_stats WHERE keyword = ?", (rule.keyword,)).fetchone()
        if not stat:
            continue
        market = stat["median_price"]
        rows = conn.execute(
            "SELECT * FROM listings WHERE keyword = ? AND status = '판매중'", (rule.keyword,)
        ).fetchall()
        for r in rows:
            if not rule.matches(r["title"]):
                continue
            shipping, fee = site_costs(r["source"], cfg)
            profit = expected_profit(market, r["price"], shipping, fee)
            local_profit = None
            region = cfg.get("sites", {}).get(r["source"], {}).get("local_region")
            if region and r["location"] and region in r["location"]:
                local_profit = expected_profit(market, r["price"], 0, fee)
            if max(profit, local_profit or profit) < min_profit:
                continue
            deals.append(Deal(
                listing_id=r["id"], keyword=rule.keyword, source=r["source"], title=r["title"],
                price=r["price"], url=r["url"], location=r["location"], market_price=market,
                basis=stat["basis"], expected_profit=profit,
                scam_suspect=r["price"] < market * scam_ratio, local_profit=local_profit,
            ))
    deals.sort(key=lambda d: d.expected_profit, reverse=True)
    return deals


def save_deals(conn: sqlite3.Connection, deals: list[Deal]) -> None:
    """후보 저장. 이번에 조건을 벗어난 매물은 알림 전이면 지우고, 알림 후면 기록으로 남긴다."""
    ids = [d.listing_id for d in deals]
    marks = ",".join("?" * len(ids)) or "NULL"
    conn.execute(f"DELETE FROM deals WHERE notified_at IS NULL AND listing_id NOT IN ({marks})", ids)
    for d in deals:
        conn.execute(
            """INSERT INTO deals (listing_id, market_price, expected_profit, scam_suspect)
               VALUES (?, ?, ?, ?)
               ON CONFLICT (listing_id) DO UPDATE SET market_price = excluded.market_price,
                 expected_profit = excluded.expected_profit, scam_suspect = excluded.scam_suspect""",
            (d.listing_id, d.market_price, d.expected_profit, int(d.scam_suspect)),
        )


if __name__ == "__main__":
    from core import db
    from core.pricing import update_price_stats

    with db.session(db.init_db()) as conn:
        for kw, mp in update_price_stats(conn).items():
            print(f"■ {kw}: " + (f"시세 {mp.median_price:,}원 (표본 {mp.sample_count}개, {mp.basis})"
                                 if mp else "표본 부족 — 건너뜀"))
        deals = find_deals(conn)
        save_deals(conn, deals)
    print(f"\n후보 매물 {len(deals)}건")
    for d in deals:
        flag = " ⚠️사기·미끼 의심" if d.scam_suspect else ""
        print(f"  [{d.keyword}] {d.price:,}원 / 시세 {d.market_price:,}원 → 순이익 {d.expected_profit:,}원"
              f"{flag}\n    {d.title[:50]}  {d.url}")
