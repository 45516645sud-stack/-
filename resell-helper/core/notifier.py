"""텔레그램 알림. 토큰·채팅 ID가 .env에 없으면 보내지 않고 건너뛴다."""
from __future__ import annotations

import os
import sqlite3

import httpx

from core.detector import Deal

SOURCE_NAMES = {"bunjang": "번개장터", "daangn": "당근"}
REMINDER = "※ 구매자 결제는 원본 확보 후에!"


def is_configured() -> bool:
    return bool(os.getenv("TELEGRAM_BOT_TOKEN") and os.getenv("TELEGRAM_CHAT_ID"))


def send(text: str) -> bool:
    token, chat_id = os.getenv("TELEGRAM_BOT_TOKEN"), os.getenv("TELEGRAM_CHAT_ID")
    if not (token and chat_id):
        return False
    r = httpx.post(
        f"https://api.telegram.org/bot{token}/sendMessage",
        json={"chat_id": chat_id, "text": text, "disable_web_page_preview": False},
        timeout=15,
    )
    return r.status_code == 200 and r.json().get("ok", False)


def format_deal(d: Deal, ai_verdict: str | None = None, ai_reason: str | None = None,
                judged_by: str | None = None) -> str:
    lines = [
        f"🔥 [{d.keyword}] {SOURCE_NAMES.get(d.source, d.source)}",
        f"가격 {d.price:,}원 / 시세 {d.market_price:,}원"
        + (" (참고용)" if d.basis != "판매완료" else ""),
        f"예상 순이익 약 {d.expected_profit:,}원",
    ]
    if d.local_profit is not None:
        lines.append(f"직거래 시 순이익 약 {d.local_profit:,}원 ({d.location})")
    if d.scam_suspect:
        lines.append("⚠️ 시세보다 너무 쌉니다 — 사기·미끼 매물 의심")
    if ai_verdict:
        lines.append(f"{judged_by or '규칙'}: {ai_verdict}" + (f" — {ai_reason}" if ai_reason else ""))
    lines += [f"링크: {d.url}", REMINDER]
    return "\n".join(lines)


def notify_new_deals(conn: sqlite3.Connection, deals: list[Deal]) -> int:
    """아직 알림 안 보낸 매물만 보내고 notified_at 기록. 보낸 건수 반환."""
    if not is_configured():
        return 0
    sent = 0
    for d in deals:
        row = conn.execute("SELECT notified_at, ai_verdict, ai_reason, judged_by FROM deals WHERE listing_id=?",
                           (d.listing_id,)).fetchone()
        if row is None or row["notified_at"] or row["ai_verdict"] == "제외":
            continue
        if send(format_deal(d, row["ai_verdict"], row["ai_reason"], row["judged_by"])):
            conn.execute("UPDATE deals SET notified_at = datetime('now','localtime') WHERE listing_id=?",
                         (d.listing_id,))
            conn.commit()
            sent += 1
    return sent
