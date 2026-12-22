"""후보 매물 판별: 상세 설명 받아오기 → 단어 규칙 → (키가 있으면) AI."""
from __future__ import annotations

import sqlite3
from typing import Callable

from collectors.base import BlockedError, Collector
from core import ai, db
from core.config import settings
from core.screening import load_rules, screen

CANDIDATE_SQL = """
    SELECT d.listing_id, d.market_price, d.ai_verdict, d.judged_by,
           l.source, l.source_id, l.keyword, l.title, l.price, l.description, l.condition, l.status
    FROM deals d JOIN listings l ON l.id = d.listing_id
    WHERE l.status = '판매중'
    ORDER BY d.expected_profit DESC
"""


def _save(conn: sqlite3.Connection, listing_id: int, v) -> None:
    conn.execute("UPDATE deals SET ai_verdict = ?, ai_reason = ?, judged_by = ? WHERE listing_id = ?",
                 (v.verdict, v.reason, v.judged_by, listing_id))


def fetch_details(conn: sqlite3.Connection, collectors: list[Collector],
                  say: Callable[[str], None] = print) -> int:
    """설명이 아직 없는 후보만 상세 조회. 받아온 건수 반환."""
    by_name = {c.name: c for c in collectors if hasattr(c, "get_detail")}
    limit = int(settings().get("collector", {}).get("detail_per_run", 60))
    todo = [r for r in conn.execute(CANDIDATE_SQL).fetchall()
            if r["description"] is None and r["source"] in by_name][:limit]
    done = 0
    for i, r in enumerate(todo, 1):
        say(f"후보 상세 확인 {i}/{len(todo)}")
        try:
            detail = by_name[r["source"]].get_detail(r["source_id"])
        except BlockedError:
            raise
        except Exception:
            continue
        if detail and detail.get("description") is None and detail.get("status"):
            detail["description"] = ""   # 설명이 비어 있는 매물: 다시 조회하지 않게 빈 문자열
        db.update_detail(conn, r["listing_id"], detail)
        conn.commit()
        done += 1
    return done


def judge_deals(conn: sqlite3.Connection, say: Callable[[str], None] = print) -> dict:
    """모든 후보에 규칙 판정. 규칙을 통과했고 AI가 켜져 있으면 아직 AI가 안 본 매물만 AI로."""
    rules = load_rules()
    use_ai = ai.enabled()
    ai_left = int(settings().get("ai", {}).get("max_judge_per_run", 30)) if use_ai else 0
    counts = {"적합": 0, "주의": 0, "제외": 0, "ai": 0}
    for r in conn.execute(CANDIDATE_SQL).fetchall():
        item = dict(r)
        rule = screen(item["title"], item["description"], item["condition"], rules)
        if rule.verdict == "제외" or r["judged_by"] != "AI":
            v = rule
            if rule.verdict != "제외" and use_ai and ai_left > 0:
                say(f"AI 판별: {item['title'][:20]}")
                v = ai.judge(item, rule)
                if v.judged_by == "AI":
                    ai_left -= 1
                    counts["ai"] += 1
            _save(conn, r["listing_id"], v)
            counts[v.verdict] += 1
        else:  # 이미 AI가 본 매물은 그대로 둔다
            counts[r["ai_verdict"] or "적합"] += 1
    conn.commit()
    return counts


def rescreen(conn: sqlite3.Connection) -> dict:
    """단어 규칙을 바꾼 뒤 네트워크 없이 바로 다시 판정 (AI는 부르지 않음)."""
    rules = load_rules()
    counts = {"적합": 0, "주의": 0, "제외": 0}
    for r in conn.execute(CANDIDATE_SQL).fetchall():
        rule = screen(r["title"], r["description"], r["condition"], rules)
        if r["judged_by"] == "AI" and rule.verdict != "제외":
            counts[r["ai_verdict"] or "적합"] += 1
            continue
        _save(conn, r["listing_id"], rule)
        counts[rule.verdict] += 1
    conn.commit()
    return counts
