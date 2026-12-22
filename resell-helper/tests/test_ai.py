from core import ai
from core.screening import Verdict

ITEM = {"keyword": "에어팟 3세대", "title": "에어팟 3세대", "price": 40000, "market_price": 60000,
        "description": "깨끗해요", "condition": "LIGHTLY_USED"}


def test_disabled_without_key(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    assert not ai.enabled()
    rule = Verdict("적합", "문제 없음")
    assert ai.judge(ITEM, rule) is rule
    assert ai.ai_post("에어팟 3세대", 60000)["by"] == "기본 틀"


def test_ai_judge_used_when_key_set(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test")
    monkeypatch.setattr(ai, "_ask_json", lambda *a, **k: {"verdict": "주의", "reason": "구성품 언급 없음"})
    v = ai.judge(ITEM, Verdict("적합", "문제 없음"))
    assert (v.verdict, v.judged_by) == ("주의", "AI")


def test_stricter_rule_wins_and_reject_skips_ai(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test")
    calls = []
    monkeypatch.setattr(ai, "_ask_json", lambda *a, **k: calls.append(1) or {"verdict": "적합", "reason": "좋음"})
    assert ai.judge(ITEM, Verdict("주의", "기스")).verdict == "주의"
    assert ai.judge(ITEM, Verdict("제외", "고장")).judged_by == "규칙"
    assert len(calls) == 1   # '제외'는 AI를 부르지 않음 (비용 절약)


def test_ai_failure_falls_back(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test")

    def boom(*a, **k):
        raise RuntimeError("network")
    monkeypatch.setattr(ai, "_ask_json", boom)
    rule = Verdict("적합", "문제 없음")
    assert ai.judge(ITEM, rule) is rule
    post = ai.ai_post("에어팟 3세대", 60000)
    assert post["by"] == "기본 틀" and "error" in post


def test_ai_post_always_has_required_sentence(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test")
    monkeypatch.setattr(ai, "_ask_json", lambda *a, **k: {"title": "에어팟 3세대 팝니다", "body": "깔끔합니다."})
    post = ai.ai_post("에어팟 3세대", 60000)
    assert post["by"] == "AI" and ai.REQUIRED_SENTENCE in post["body"]


def test_template_post_never_invents_condition():
    body = ai.template_post("애플펜슬 2세대", 70000)["body"]
    assert "70,000원" in body and ai.REQUIRED_SENTENCE in body
    assert "채팅으로 안내" in body and "새상품" not in body
