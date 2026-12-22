"""JSON API — 웹 화면의 자바스크립트가 쓰고, 나중에 앱을 붙일 때도 그대로 쓴다."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException

from core import db
from web import queries
from web.deps import require_login
from core.watcher import watch_service
from web.jobs import survey_job

router = APIRouter(prefix="/api", dependencies=[Depends(require_login)])


@router.post("/survey")
def start_survey():
    started = survey_job.start()
    return {"started": started, "state": survey_job.snapshot()}


@router.get("/survey")
def survey_status():
    return survey_job.snapshot()


@router.get("/deals")
def list_deals():
    with db.session() as conn:
        return queries.deals(conn)


@router.get("/stats")
def list_stats():
    with db.session() as conn:
        return queries.price_stats(conn)


@router.get("/watch")
def list_watch():
    with db.session() as conn:
        return queries.watch_list(conn)


@router.get("/watch/status")
def watch_status():
    return watch_service.snapshot()


@router.post("/watch/check")
def watch_check():
    return {"result": watch_service.run_once(force=True), "state": watch_service.snapshot()}


@router.post("/watch/{listing_id}")
def add_watch(listing_id: int):
    with db.session() as conn:
        row = queries.listing(conn, listing_id)
        if not row:
            raise HTTPException(404, "매물이 없습니다")
        conn.execute(
            "INSERT OR IGNORE INTO watch (listing_id, last_status) VALUES (?, ?)",
            (listing_id, row["status"]),
        )
    return {"ok": True}


@router.delete("/watch/{listing_id}")
def remove_watch(listing_id: int):
    with db.session() as conn:
        conn.execute("DELETE FROM watch WHERE listing_id = ?", (listing_id,))
    return {"ok": True}
