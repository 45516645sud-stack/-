"""AI 판별·게시글 작성. ANTHROPIC_API_KEY가 있을 때만 켜진다.

키가 없거나 AI 호출이 실패하면 단어 규칙 판정과 기본 게시글 틀로 동작한다.
"""
from __future__ import annotations

import json
import logging
import os

from core.config import settings
from core.screening import CONDITION_LABELS, Verdict

log = logging.getLogger("resell.ai")

REQUIRED_SENTENCE = "대표 이미지입니다. 실물 사진과 상태는 채팅으로 보내드려요."
SEVERITY = {"적합": 0, "주의": 1, "제외": 2}

JUDGE_SCHEMA = {
    "type": "object",
    "properties": {
        "verdict": {"type": "string", "enum": ["적합", "주의", "제외"]},
        "reason": {"type": "string"},
    },
    "required": ["verdict", "reason"],
    "additionalProperties": False,
}
POST_SCHEMA = {
    "type": "object",
    "properties": {"title": {"type": "string"}, "body": {"type": "string"}},
    "required": ["title", "body"],
    "additionalProperties": False,
}

JUDGE_SYSTEM = """너는 중고거래 리셀러를 돕는다. 매물 하나를 보고 되팔기 위해 사도 되는지 판정한다.
- 제외: 찾는 모델과 다른 모델/세대이거나, 부품·한쪽만·빈 상자이거나, 고장·파손·작동 이상이 있거나, 가품 의심이 있을 때.
- 주의: 기스·사용감·구성품 누락처럼 확인이 필요한 점이 있거나, 선입금 요구·외부 메신저 유도 같은 수상한 거래 방식이 보일 때.
- 적합: 위 문제가 보이지 않을 때.
설명에 없는 내용은 추측하지 않는다. reason은 한국어 한 문장, 40자 이내."""

WRITE_SYSTEM = f"""너는 중고거래 판매글을 쓴다. 한국어로, 짧고 깔끔하게.
규칙:
- 입력에 없는 상태(새상품급, 무하자, 풀박스 등)를 지어내지 않는다. 상태 정보가 없으면 "채팅으로 안내드려요"라고 쓴다.
- 본문에 이 문장을 그대로 넣는다: "{REQUIRED_SENTENCE}"
- 과장 표현, 이모지 남발, 해시태그는 쓰지 않는다.
- title은 40자 이내."""


def enabled() -> bool:
    if not os.getenv("ANTHROPIC_API_KEY"):
        return False
    try:
        import anthropic  # noqa: F401
    except ImportError:
        return False
    return True


def _ai_cfg() -> dict:
    return settings().get("ai", {}) or {}


def _ask_json(system: str, user: str, schema: dict, effort: str, max_tokens: int) -> dict:
    import anthropic

    client = anthropic.Anthropic()
    response = client.beta.messages.create(
        model=_ai_cfg().get("model", "claude-opus-5-6"),
        max_tokens=max_tokens,
        system=system,
        messages=[{"role": "user", "content": user}],
        output_config={"effort": effort, "format": {"type": "json_schema", "schema": schema}},
        # 안전 분류기가 거절하면 서버가 알아서 다른 모델로 다시 시도한다.
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
    )
    if response.stop_reason != "end_turn":  # refusal, max_tokens, schema_enforcement_failed ...
        raise RuntimeError(f"AI 응답을 쓸 수 없음: {response.stop_reason}")
    text = next(b.text for b in reversed(response.content) if b.type == "text")
    return json.loads(text)


# ---- 판별 -----------------------------------------------------------------
def judge(item: dict, rule: Verdict) -> Verdict:
    """규칙에서 '제외'면 그대로. 아니면 AI가 켜져 있을 때만 AI 판정을 더해 더 엄격한 쪽을 쓴다."""
    if rule.verdict == "제외" or not enabled():
        return rule
    user = json.dumps({
        "찾는 모델(키워드)": item.get("keyword"),
        "제목": item.get("title"),
        "가격": item.get("price"),
        "시세": item.get("market_price"),
        "판매자 표기 상태": CONDITION_LABELS.get(item.get("condition") or "", item.get("condition")),
        "상세 설명": (item.get("description") or "(없음)")[:3000],
    }, ensure_ascii=False, indent=1)
    try:
        data = _ask_json(JUDGE_SYSTEM, user, JUDGE_SCHEMA, _ai_cfg().get("judge_effort", "low"), 1024)
    except Exception as e:
        log.warning("AI 판별 실패, 규칙 판정 사용: %s", e)
        return rule
    ai = Verdict(data["verdict"], data["reason"].strip()[:80], "AI")
    if SEVERITY.get(rule.verdict, 0) > SEVERITY.get(ai.verdict, 0):
        return Verdict(rule.verdict, f"{ai.reason} / {rule.reason}", "AI")
    return ai


# ---- 게시글 ---------------------------------------------------------------
def template_post(product: str, price: int, condition: str = "", components: str = "",
                  shipping: str = "택배", memo: str = "") -> dict:
    """API 키 없이 쓰는 기본 판매글 틀."""
    title = f"{product.strip()} 판매합니다"
    lines = [
        f"{product.strip()} 판매합니다.",
        "",
        f"■ 가격: {price:,}원",
        f"■ 상태: {condition.strip() or '실물 사진과 함께 채팅으로 안내드려요'}",
        f"■ 구성품: {components.strip() or '채팅으로 문의해 주세요'}",
        f"■ 거래: {shipping.strip() or '택배'}",
    ]
    if memo.strip():
        lines += ["", memo.strip()]
    lines += ["", REQUIRED_SENTENCE, "궁금한 점은 편하게 채팅 주세요."]
    return {"title": title, "body": "\n".join(lines), "by": "기본 틀"}


def ensure_required_sentence(body: str) -> str:
    return body if REQUIRED_SENTENCE in body else body.rstrip() + "\n\n" + REQUIRED_SENTENCE


def ai_post(product: str, price: int, condition: str = "", components: str = "",
            shipping: str = "택배", memo: str = "", source_description: str | None = None) -> dict:
    """AI 초안. 실패하면 기본 틀을 돌려준다."""
    base = template_post(product, price, condition, components, shipping, memo)
    if not enabled():
        return base
    user = json.dumps({
        "상품명": product, "판매가": f"{price:,}원",
        "내가 확인한 상태": condition or "(없음)", "구성품": components or "(없음)",
        "거래 방식": shipping, "추가로 쓸 말": memo or "(없음)",
        "참고: 원본 매물 설명(그대로 베끼지 말 것)": (source_description or "(없음)")[:2000],
    }, ensure_ascii=False, indent=1)
    try:
        data = _ask_json(WRITE_SYSTEM, user, POST_SCHEMA, _ai_cfg().get("write_effort", "medium"), 4096)
    except Exception as e:
        log.warning("AI 게시글 실패, 기본 틀 사용: %s", e)
        return {**base, "error": str(e)}
    return {"title": data["title"].strip()[:60], "body": ensure_required_sentence(data["body"].strip()),
            "by": "AI"}
