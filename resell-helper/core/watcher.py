"""고른 매물(watch 테이블)의 원본 상태 감시.

웹 서버가 켜져 있는 동안 APScheduler가 settings.yaml의 watcher.interval_min 마다 check_all()을 돌린다.
상태가 예약중·판매완료·삭제됨으로 바뀌면 텔레그램으로 한 번만 알린다.
다시 판매중으로 돌아오면 alerted를 풀어서 다음 변화 때 다시 알린다.

터미널에서 한 번 확인: python -m core.watcher
"""
from __future__ import annotations

import logging
import os
import threading
import time
from datetime import datetime, timedelta

from collectors.base import BlockedError, Collector
from core import db, notifier
from core.config import settings

log = logging.getLogger("resell.watcher")

GONE = ("예약중", "판매완료", "삭제됨")
PAUSE_ON_BLOCK = timedelta(minutes=30)
JOB_ID = "watch-check"


def default_collectors() -> list[Collector]:
    from collectors.bunjang import BunjangCollector
    return [BunjangCollector()]


def alert_text(row: dict, status: str) -> str:
    my = row.get("my_post_url")
    lines = [
        f"⚠️ 원본 매물이 [{status}](으)로 바뀌었어요. 내 글을 내려주세요: "
        + (my if my else "(내 글 링크를 아직 입력하지 않았어요)"),
        f"원본: {row['title']} ({row['price']:,}원)",
        f"링크: {row['url']}",
    ]
    if status == "삭제됨":
        lines.append("(원본 글이 삭제되었거나 판매자가 숨겼어요)")
    lines.append("※ 이미 구매자와 대화 중이면 결제 전에 사정을 알려 주세요.")
    return "\n".join(lines)


def check_all(conn, collectors: list[Collector]) -> dict:
    """감시 중인 매물 전부 확인. 결과 요약 반환. 차단 징후면 BlockedError를 그대로 올린다."""
    by_name = {c.name: c for c in collectors}
    rows = conn.execute(
        """SELECT w.listing_id, w.my_post_url, w.last_status, w.alerted,
                  l.source, l.source_id, l.title, l.price, l.url
           FROM watch w JOIN listings l ON l.id = w.listing_id"""
    ).fetchall()
    result = {"checked": 0, "changed": [], "alerted": 0, "errors": []}
    for r in rows:
        col = by_name.get(r["source"])
        if col is None:
            continue
        try:
            status = col.get_status(r["source_id"])
        except BlockedError:
            raise
        except Exception as e:  # 한 매물 실패가 나머지를 막지 않게
            result["errors"].append(f"{r['title'][:20]}: {e}")
            continue
        result["checked"] += 1
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        alerted = r["alerted"]
        if status != r["last_status"]:
            result["changed"].append((r["title"], r["last_status"], status))
        if status in GONE and not alerted:
            notifier.send(alert_text(dict(r), status))   # 텔레그램 미설정이면 화면에만 표시
            alerted = 1
            result["alerted"] += 1
        elif status == "판매중" and alerted:
            alerted = 0   # 다시 판매중 → 다음 변화 때 다시 알림
        conn.execute("UPDATE watch SET last_status=?, last_checked_at=?, alerted=? WHERE listing_id=?",
                     (status, now, alerted, r["listing_id"]))
        conn.execute("UPDATE listings SET status=? WHERE id=?", (status, r["listing_id"]))
        conn.commit()
    return result


class WatchService:
    """APScheduler로 check_all을 주기적으로 돌린다. 웹 서버 프로세스 안에서 하나만 만든다."""

    def __init__(self, collectors_factory=default_collectors):
        self._factory = collectors_factory
        self._lock = threading.Lock()   # 정기 실행과 [지금 확인]이 겹치지 않게
        self.scheduler = None
        self.last_run: str | None = None
        self.last_result: dict | None = None
        self.last_error: str | None = None
        self.paused_until: datetime | None = None

    @staticmethod
    def interval_min() -> int:
        return max(1, int(settings().get("watcher", {}).get("interval_min", 4)))

    def start(self) -> None:
        if os.getenv("RESELL_WATCHER", "1") == "0":   # 테스트 등에서 끄기
            return
        from apscheduler.schedulers.background import BackgroundScheduler

        self.scheduler = BackgroundScheduler()   # 컴퓨터의 시간대 사용 (Docker는 TZ=Asia/Seoul)
        self.scheduler.add_job(self.run_once, "interval", minutes=self.interval_min(), id=JOB_ID,
                               max_instances=1, coalesce=True,
                               next_run_time=datetime.now() + timedelta(seconds=30))
        self.scheduler.start()
        log.info("원본 매물 감시 시작: %d분마다", self.interval_min())

    def stop(self) -> None:
        if self.scheduler:
            self.scheduler.shutdown(wait=False)
            self.scheduler = None

    def reschedule(self, minutes: int) -> None:
        if self.scheduler:
            self.scheduler.reschedule_job(JOB_ID, trigger="interval", minutes=max(1, minutes))

    def next_run(self) -> str | None:
        job = self.scheduler.get_job(JOB_ID) if self.scheduler else None
        return job.next_run_time.strftime("%Y-%m-%d %H:%M:%S") if job and job.next_run_time else None

    def run_once(self, force: bool = False) -> dict | None:
        if self.paused_until and datetime.now() < self.paused_until and not force:
            return None
        if not self._lock.acquire(blocking=False):
            return None   # 이미 확인 중
        try:
            with db.session() as conn:
                n = conn.execute("SELECT COUNT(*) FROM watch").fetchone()[0]
                if n == 0:
                    self.last_result = {"checked": 0, "changed": [], "alerted": 0, "errors": []}
                    return self.last_result
                self.last_result = check_all(conn, self._factory())
            self.last_error, self.paused_until = None, None
            return self.last_result
        except BlockedError as e:
            self.paused_until = datetime.now() + PAUSE_ON_BLOCK
            self.last_error = f"{e} — {self.paused_until:%H:%M}까지 감시를 쉽니다"
            notifier.send(f"🚫 {self.last_error}")
            return None
        except Exception as e:
            self.last_error = f"{type(e).__name__}: {e}"
            log.exception("감시 실패")
            return None
        finally:
            self.last_run = time.strftime("%Y-%m-%d %H:%M:%S")
            self._lock.release()

    def snapshot(self) -> dict:
        return {"running": self.scheduler is not None, "interval_min": self.interval_min(),
                "last_run": self.last_run, "next_run": self.next_run(), "last_result": self.last_result,
                "last_error": self.last_error,
                "paused_until": self.paused_until.strftime("%H:%M") if self.paused_until else None}


watch_service = WatchService()


if __name__ == "__main__":
    with db.session(db.init_db()) as c:
        print(check_all(c, default_collectors()))
