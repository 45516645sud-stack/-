"""단어 규칙으로 매물 판별 (API 키 없이 항상 동작).

결과: 적합 / 주의 / 제외 + 한 줄 이유.
"""
from __future__ import annotations

from dataclasses import dataclass

from core.config import load_yaml, save_yaml

HEADER = """# 매물 판별 단어 규칙. 웹 화면의 [설정]에서도 고칠 수 있다.
# 제목 + 상세 설명에서 찾는다(띄어쓰기 무시). 단어 바로 뒤(6글자 안)에 '없'·'전혀' 같은 부정어가 있으면 무시한다."""
NEGATION_WINDOW = 6
CLAUSE_BREAKS = ",.!?~/;:()[]|·\n"   # 부정어는 같은 구절 안에서만 본다

CONDITION_LABELS = {
    "NEW": "새상품",
    "LIKE_NEW": "거의 새것",
    "LIGHTLY_USED": "사용감 적음",
    "HEAVILY_USED": "사용감 많음",
    "DAMAGED": "고장·파손",
}


@dataclass
class Verdict:
    verdict: str          # 적합 / 주의 / 제외
    reason: str
    judged_by: str = "규칙"


def _norm(s: str) -> str:
    return "".join((s or "").split()).lower()


def _norm_keep_breaks(s: str) -> str:
    """띄어쓰기는 지우되 줄바꿈은 구절 경계로 남긴다."""
    return "\n".join(_norm(line) for line in (s or "").splitlines())


def load_rules() -> dict:
    cfg = load_yaml("screening.yaml")
    return {k: [w for w in (cfg.get(k) or []) if str(w).strip()]
            for k in ("reject", "caution", "negation")}


def save_rules(reject: list[str], caution: list[str], negation: list[str] | None = None) -> None:
    cur = load_rules()
    save_yaml("screening.yaml", {
        "reject": reject, "caution": caution,
        "negation": negation if negation is not None else cur["negation"],
    }, HEADER)


def find_words(text: str, words: list[str], negation: list[str]) -> list[str]:
    """text에서 찾은 단어 목록 (바로 뒤에 부정어가 오는 경우는 뺀다)."""
    t = _norm_keep_breaks(text)
    negs = [_norm(n) for n in negation if n]
    hits = []
    for w in words:
        nw = _norm(str(w))
        start = t.find(nw)
        while start != -1:
            after = t[start + len(nw): start + len(nw) + NEGATION_WINDOW]
            for i, ch in enumerate(after):
                if ch in CLAUSE_BREAKS:
                    after = after[:i]
                    break
            if not any(n in after for n in negs):
                hits.append(str(w))
                break
            start = t.find(nw, start + 1)
    return hits


def screen(title: str, description: str | None, condition: str | None = None,
           rules: dict | None = None) -> Verdict:
    rules = rules or load_rules()
    text = f"{title}\n{description or ''}"
    rejected = find_words(text, rules["reject"], rules["negation"])
    if condition == "DAMAGED":
        rejected.append("판매자 표기: 고장·파손")
    if rejected:
        return Verdict("제외", "하자·가품 의심: " + ", ".join(rejected[:4]))
    cautions = find_words(text, rules["caution"], rules["negation"])
    if condition == "HEAVILY_USED":
        cautions.append("판매자 표기: 사용감 많음")
    if cautions:
        return Verdict("주의", "확인 필요: " + ", ".join(cautions[:4]))
    if description is None:
        return Verdict("적합", "제목에 문제 단어 없음 (상세 설명은 아직 확인 못 함)")
    return Verdict("적합", "제목·설명에 문제 단어 없음")
