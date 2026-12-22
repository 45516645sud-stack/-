import pytest

from collectors.base import BlockedError, Collector
from core import db, notifier, watcher


class StatusCollector(Collector):
    name = "bunjang"

    def __init__(self):
        self.status = "판매중"
        self.block = False

    def search(self, keyword, **kw):
        return []

    def get_status(self, source_id):
        if self.block:
            raise BlockedError("번개장터: HTTP 429 — 차단 징후")
        return self.status


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("RESELL_DB_PATH", str(tmp_path / "t.db"))
    sent = []
    monkeypatch.setattr(notifier, "send", lambda text: sent.append(text) or True)
    path = db.init_db()
    with db.session(path) as c:
        lid = db.upsert_listing(c, dict(source="bunjang", source_id="1", keyword="에어팟 3세대",
                                        title="에어팟 3세대 급처", price=40000, url="https://x/1"))
        c.execute("INSERT INTO watch (listing_id, my_post_url, last_status) VALUES (?, ?, '판매중')",
                  (lid, "https://m.bunjang.co.kr/products/999"))
    return StatusCollector(), sent


def check(col):
    with db.session() as c:
        r = watcher.check_all(c, [col])
        w = dict(c.execute("SELECT * FROM watch").fetchone())
    return r, w


def test_alert_once_then_reset(env):
    col, sent = env
    r, w = check(col)
    assert r["checked"] == 1 and not sent and w["last_checked_at"]

    col.status = "예약중"
    r, w = check(col)
    assert len(sent) == 1 and w["alerted"] == 1 and w["last_status"] == "예약중"
    assert "[예약중]" in sent[0] and "products/999" in sent[0]   # 내 글 링크 포함

    check(col)
    assert len(sent) == 1            # 같은 상태면 다시 안 보냄

    col.status = "판매중"
    r, w = check(col)
    assert w["alerted"] == 0         # 다시 판매중 → 해제
    col.status = "판매완료"
    check(col)
    assert len(sent) == 2 and "[판매완료]" in sent[1]


def test_deleted_listing_alert_mentions_hidden(env):
    col, sent = env
    col.status = "삭제됨"
    check(col)
    assert "삭제되었거나 판매자가 숨겼어요" in sent[0]
    with db.session() as c:
        assert c.execute("SELECT status FROM listings").fetchone()[0] == "삭제됨"


def test_service_pauses_on_block(env):
    col, sent = env
    col.block = True
    svc = watcher.WatchService(lambda: [col])
    assert svc.run_once() is None
    assert svc.paused_until is not None and "쉽니다" in svc.last_error
    assert sent and sent[0].startswith("🚫")
    col.block = False
    assert svc.run_once() is None              # 쉬는 중에는 정기 확인 건너뜀
    assert svc.run_once(force=True)["checked"] == 1   # [지금 확인]은 바로 실행
    assert svc.paused_until is None
