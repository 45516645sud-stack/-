import shutil
import time

import pytest
from fastapi.testclient import TestClient

from collectors.base import Collector, Listing
from core import config


class FakeCollector(Collector):
    name = "bunjang"

    def search(self, keyword, **kw):
        if keyword != "에어팟 3세대":
            return []
        sold = [Listing("bunjang", f"s{i}", keyword, "에어팟 3세대", p, f"https://x/s{i}", "판매완료")
                for i, p in enumerate([90000, 95000, 100000, 95000, 98000])]
        return sold + [Listing("bunjang", "a1", keyword, "에어팟 3세대 급처", 60000, "https://x/a1"),
                       Listing("bunjang", "a2", keyword, "에어팟 3세대 싸게", 55000, "https://x/a2")]

    def get_detail(self, source_id):
        desc = {"a1": "깨끗해요, 하자 없음", "a2": "왼쪽이 충전이 안 돼요"}.get(source_id, "")
        return {"status": "판매중", "description": desc, "condition": "LIGHTLY_USED"}

    def get_status(self, source_id):
        return "판매중"


@pytest.fixture
def client(tmp_path, monkeypatch):
    cfg = tmp_path / "config"
    shutil.copytree(config.CONFIG_DIR, cfg)
    monkeypatch.setattr(config, "CONFIG_DIR", cfg)
    monkeypatch.setenv("RESELL_DB_PATH", str(tmp_path / "t.db"))
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setenv("APP_PASSWORD", "pw-1234")
    monkeypatch.setenv("RESELL_WATCHER", "0")   # 테스트에서는 자동 감시 끄기
    import core.pipeline as pl
    monkeypatch.setattr(pl, "default_collectors", lambda: [FakeCollector()])
    from web.main import app
    with TestClient(app) as c:
        yield c


def login(c):
    r = c.post("/login", data={"password": "pw-1234"}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/"


def test_requires_login(client):
    assert client.get("/", follow_redirects=False).headers["location"] == "/login"
    assert client.get("/api/deals").status_code == 401
    assert client.get("/healthz").status_code == 200
    r = client.post("/login", data={"password": "wrong"}, follow_redirects=True)
    assert "비밀번호가 맞지 않습니다" in r.text


def test_localhost_without_password(client, monkeypatch):
    monkeypatch.setenv("APP_PASSWORD", "")
    assert client.get("/").status_code == 200   # TestClient는 로컬 요청으로 취급


def test_survey_flow_and_watch(client):
    login(client)
    assert client.post("/api/survey").json()["started"] is True
    for _ in range(50):
        s = client.get("/api/survey").json()
        if not s["running"]:
            break
        time.sleep(0.1)
    assert s["error"] is None and s["summary"]["deals"] == 2
    assert s["summary"]["judged"]["제외"] == 1          # '충전이 안 돼요' → 제외
    deals = client.get("/api/deals").json()
    assert [d["title"] for d in deals] == ["에어팟 3세대 급처"]   # 제외 매물은 목록에서 빠짐
    assert deals[0]["market_price"] == 95000 and deals[0]["ai_verdict"] == "적합"
    assert "에어팟 3세대 싸게" in client.get("/?show=excluded").text
    page = client.get("/")
    assert "에어팟 3세대 급처" in page.text and "95,000원" in page.text

    lid = deals[0]["listing_id"]
    client.post(f"/watch/{lid}")
    client.post(f"/watch/{lid}/post-url", data={"my_post_url": "https://m.bunjang.co.kr/products/1"})
    w = client.get("/api/watch").json()
    assert w[0]["my_post_url"].endswith("/products/1")
    assert "감시 중" in client.get("/").text
    page = client.get(f"/draft/{lid}")
    assert page.status_code == 200 and 'value="ai"' not in page.text   # 키가 없으면 버튼 없음
    r = client.post(f"/draft/{lid}", data={"product": "에어팟 3세대", "price": 90000, "condition": "",
                                            "components": "본체, 케이스", "shipping": "택배", "memo": "",
                                            "mode": "template"})
    assert "90,000원" in r.text and "대표 이미지입니다" in r.text and "본체, 케이스" in r.text


def test_keywords_and_settings(client):
    login(client)
    client.post("/keywords/add", data={"category": "무선 이어폰", "keyword": "에어팟 프로 2세대",
                                       "must": "에어팟, 프로, 2세대", "exclude": "한쪽"})
    from core.keywords import load_rules
    added = [r for r in load_rules() if r.keyword == "에어팟 프로 2세대"]
    assert added and added[0].must == ["에어팟", "프로", "2세대"]
    assert "<b>에어팟 프로 2세대</b>" in client.get("/keywords").text
    client.post("/keywords/delete", data={"keyword": "에어팟 프로 2세대"})
    assert all(r.keyword != "에어팟 프로 2세대" for r in load_rules())

    client.post("/settings", data={"min_profit": 15000, "bunjang_shipping": 3500, "bunjang_fee_pct": 3})
    s = config.settings()
    assert s["profit"]["min_profit"] == 15000
    assert s["sites"]["bunjang"] == {**s["sites"]["bunjang"], "shipping_fee": 3500, "fee_rate": 0.03}
    assert "# 최소 예상 순이익" in (config.CONFIG_DIR / "settings.yaml").read_text()  # 주석 유지


def test_screening_words_edit_rescreens(client):
    login(client)
    client.post("/api/survey")
    for _ in range(50):
        if not client.get("/api/survey").json()["running"]:
            break
        time.sleep(0.1)
    r = client.post("/screening", data={"reject": "충전이안, 깨끗", "caution": "기스"},
                    follow_redirects=True)
    assert "제외 2" in r.text          # '깨끗'을 제외어로 넣으면 a1도 제외됨
    from core.screening import load_rules
    assert load_rules()["reject"] == ["충전이안", "깨끗"]


def test_watch_alert_banner_and_ack(client, monkeypatch):
    from core import db, notifier, watcher
    sent = []
    monkeypatch.setattr(notifier, "send", lambda t: sent.append(t) or True)

    class Gone(FakeCollector):
        def get_status(self, source_id):
            return "판매완료"
    monkeypatch.setattr(watcher.watch_service, "_factory", lambda: [Gone()])
    login(client)
    with db.session() as c:
        lid = db.upsert_listing(c, dict(source="bunjang", source_id="w1", keyword="에어팟 3세대",
                                        title="감시용 매물", price=40000, url="https://x/w1"))
    client.post(f"/watch/{lid}")
    r = client.post("/watch/check", follow_redirects=True)
    assert "감시용 매물" in r.text and "판매완료" in r.text and len(sent) == 1
    assert "원본 매물이 [판매완료]" in client.get("/").text          # 모든 화면에 경고 띠
    client.post(f"/watch/{lid}/ack")
    assert "원본 매물이 [판매완료]" not in client.get("/").text
    assert client.get("/api/watch/status").json()["interval_min"] == 4
