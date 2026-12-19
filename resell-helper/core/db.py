"""SQLite 테이블 정의와 공통 조회.

실행: python -m core.db   → DB 파일과 테이블 생성
"""
from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from core.config import db_path

# 상태값은 한글로 통일: 판매중 / 예약중 / 판매완료 / 삭제됨
STATUSES = ("판매중", "예약중", "판매완료", "삭제됨")

SCHEMA = """
CREATE TABLE IF NOT EXISTS listings (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    source       TEXT NOT NULL,              -- bunjang / daangn
    source_id    TEXT NOT NULL,              -- 사이트 내 매물 번호
    keyword      TEXT NOT NULL,
    title        TEXT NOT NULL,
    price        INTEGER NOT NULL,
    status       TEXT NOT NULL DEFAULT '판매중',
    url          TEXT NOT NULL,
    location     TEXT,
    posted_at    TEXT,
    collected_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    description  TEXT,
    UNIQUE (source, source_id)
);
CREATE INDEX IF NOT EXISTS idx_listings_keyword ON listings (keyword, status);

CREATE TABLE IF NOT EXISTS price_stats (
    keyword      TEXT PRIMARY KEY,
    median_price INTEGER NOT NULL,
    sample_count INTEGER NOT NULL,
    basis        TEXT NOT NULL DEFAULT '판매완료',  -- 판매완료 / 판매중(참고용)
    updated_at   TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

CREATE TABLE IF NOT EXISTS deals (
    listing_id      INTEGER PRIMARY KEY REFERENCES listings(id),
    market_price    INTEGER NOT NULL,
    expected_profit INTEGER NOT NULL,
    scam_suspect    INTEGER NOT NULL DEFAULT 0,
    ai_verdict      TEXT,                    -- 적합 / 주의 / 제외
    ai_reason       TEXT,
    notified_at     TEXT                     -- NULL이면 아직 알림 안 보냄
);

CREATE TABLE IF NOT EXISTS watch (
    listing_id      INTEGER PRIMARY KEY REFERENCES listings(id),
    my_post_url     TEXT,
    last_status     TEXT,
    last_checked_at TEXT,
    alerted         INTEGER NOT NULL DEFAULT 0
);
"""


def connect(path: Path | None = None) -> sqlite3.Connection:
    path = Path(path) if path else db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


@contextmanager
def session(path: Path | None = None) -> Iterator[sqlite3.Connection]:
    conn = connect(path)
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db(path: Path | None = None) -> Path:
    path = Path(path) if path else db_path()
    with session(path) as conn:
        conn.executescript(SCHEMA)
    return path


def upsert_listing(conn: sqlite3.Connection, item: dict) -> int:
    """매물 저장. 이미 있으면 가격·상태·제목 등을 최신 값으로 갱신. listings.id 반환."""
    conn.execute(
        """
        INSERT INTO listings (source, source_id, keyword, title, price, status, url,
                              location, posted_at, description)
        VALUES (:source, :source_id, :keyword, :title, :price, :status, :url,
                :location, :posted_at, :description)
        ON CONFLICT (source, source_id) DO UPDATE SET
            title = excluded.title,
            price = excluded.price,
            status = excluded.status,
            location = COALESCE(excluded.location, listings.location),
            description = COALESCE(excluded.description, listings.description),
            collected_at = datetime('now', 'localtime')
        """,
        {
            "location": None,
            "posted_at": None,
            "description": None,
            "status": "판매중",
            **item,
        },
    )
    row = conn.execute(
        "SELECT id FROM listings WHERE source = ? AND source_id = ?",
        (item["source"], item["source_id"]),
    ).fetchone()
    return row["id"]


def table_names(conn: sqlite3.Connection) -> list[str]:
    rows = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
    ).fetchall()
    return [r["name"] for r in rows]


if __name__ == "__main__":
    p = init_db()
    with session(p) as c:
        print(f"DB 생성 완료: {p}")
        for name in table_names(c):
            n = c.execute(f"SELECT COUNT(*) FROM {name}").fetchone()[0]
            print(f"  - {name} ({n}행)")
