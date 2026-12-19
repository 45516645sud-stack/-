"""화면에 보여줄 데이터 조회 (HTML 화면과 JSON API가 함께 쓴다)."""
from __future__ import annotations

import sqlite3

from core.config import settings
from core.keywords import load_rules


def deals(conn: sqlite3.Connection, limit: int = 200) -> list[dict]:
    min_profit = int(settings().get("profit", {}).get("min_profit", 10000))
    rows = conn.execute(
        """SELECT d.listing_id, d.market_price, d.expected_profit, d.scam_suspect,
                  d.ai_verdict, d.ai_reason, d.notified_at,
                  l.source, l.keyword, l.title, l.price, l.url, l.location, l.status,
                  l.posted_at, l.collected_at,
                  p.basis, (w.listing_id IS NOT NULL) AS watching
           FROM deals d
           JOIN listings l ON l.id = d.listing_id
           LEFT JOIN price_stats p ON p.keyword = l.keyword
           LEFT JOIN watch w ON w.listing_id = d.listing_id
           WHERE l.status = '판매중' AND d.expected_profit >= ?
             AND COALESCE(d.ai_verdict, '') != '제외'
           ORDER BY d.scam_suspect ASC, d.expected_profit DESC
           LIMIT ?""",
        (min_profit, limit),
    ).fetchall()
    return [dict(r) for r in rows]


def price_stats(conn: sqlite3.Connection) -> list[dict]:
    stats = {r["keyword"]: dict(r) for r in conn.execute("SELECT * FROM price_stats")}
    counts = {r["keyword"]: r["n"] for r in conn.execute(
        "SELECT keyword, COUNT(*) AS n FROM listings GROUP BY keyword")}
    out = []
    for rule in load_rules():
        s = stats.get(rule.keyword)
        out.append({
            "keyword": rule.keyword,
            "category": rule.category,
            "median_price": s["median_price"] if s else None,
            "sample_count": s["sample_count"] if s else 0,
            "basis": s["basis"] if s else None,
            "updated_at": s["updated_at"] if s else None,
            "listings": counts.get(rule.keyword, 0),
        })
    return out


def watch_list(conn: sqlite3.Connection) -> list[dict]:
    rows = conn.execute(
        """SELECT w.*, l.title, l.price, l.url, l.keyword, l.source, l.status
           FROM watch w JOIN listings l ON l.id = w.listing_id
           ORDER BY w.alerted DESC, l.keyword"""
    ).fetchall()
    return [dict(r) for r in rows]


def listing(conn: sqlite3.Connection, listing_id: int) -> dict | None:
    r = conn.execute(
        """SELECT l.*, d.market_price, d.expected_profit FROM listings l
           LEFT JOIN deals d ON d.listing_id = l.id WHERE l.id = ?""", (listing_id,)
    ).fetchone()
    return dict(r) if r else None
