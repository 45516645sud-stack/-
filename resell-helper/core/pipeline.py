"""[조사 시작] 한 번의 전체 흐름: 수집 → 시세 → 탐지 → 알림.

웹 화면과 터미널(python -m core.pipeline) 양쪽에서 쓴다.
"""
from __future__ import annotations

from typing import Callable

from collectors.base import BlockedError, Collector
from collectors.bunjang import BunjangCollector
from core import db, notifier
from core.detector import find_deals, save_deals
from core.keywords import load_rules
from core.pricing import update_price_stats

Progress = Callable[[str, int, int], None]  # (메시지, 현재, 전체)


def default_collectors() -> list[Collector]:
    return [BunjangCollector()]


def run_survey(progress: Progress | None = None, collectors: list[Collector] | None = None) -> dict:
    say = progress or (lambda msg, i, n: print(f"[{i}/{n}] {msg}"))
    rules = load_rules()
    collectors = collectors if collectors is not None else default_collectors()
    total = len(rules) * len(collectors) + 1
    step = 0
    summary = {"collected": 0, "errors": [], "deals": 0, "notified": 0}
    blocked: set[str] = set()

    path = db.init_db()
    with db.session(path) as conn:
        for col in collectors:
            for rule in rules:
                step += 1
                if col.name in blocked:
                    continue
                say(f"{col.name} · '{rule.keyword}' 수집 중", step, total)
                try:
                    items = col.search(rule.keyword)
                except BlockedError as e:
                    blocked.add(col.name)
                    summary["errors"].append(str(e))
                    notifier.send(f"🚫 {e}")
                    continue
                except Exception as e:  # 한 키워드 실패가 전체를 멈추지 않게
                    summary["errors"].append(f"{col.name} '{rule.keyword}': {e}")
                    continue
                for it in items:
                    db.upsert_listing(conn, it.as_dict())
                conn.commit()
                summary["collected"] += len(items)
                if not items:
                    summary["errors"].append(f"{col.name} '{rule.keyword}': 0건 — 사이트 구조 변경 의심")

        step += 1
        say("시세 계산 · 저평가 탐지", step, total)
        update_price_stats(conn, rules)
        deals = find_deals(conn, rules)
        save_deals(conn, deals)
        conn.commit()
        summary["deals"] = len(deals)
        summary["notified"] = notifier.notify_new_deals(conn, deals)
    say("완료", total, total)
    return summary


if __name__ == "__main__":
    print(run_survey())
