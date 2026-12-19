"""keywords.yaml 해석: 키워드 목록, 제목 매칭(필수 단어·제외어)."""
from __future__ import annotations

from dataclasses import dataclass, field

from core.config import keywords as load_keywords
from core.config import save_yaml

HEADER = """# 품목·키워드·제외어. 웹 화면의 [키워드 관리]에서도 추가·삭제할 수 있다.
# must: 제목(띄어쓰기 무시)에 모두 들어 있어야 하는 단어. 생략하면 키워드를 띄어쓰기로 나눈 단어 전부.
# exclude: 제목에 하나라도 있으면 시세 계산과 탐지에서 모두 뺀다. (common_exclude는 모든 키워드에 적용)"""


def _norm(s: str) -> str:
    return "".join(s.split()).lower()


@dataclass
class KeywordRule:
    keyword: str
    category: str
    must: list[str] = field(default_factory=list)
    exclude: list[str] = field(default_factory=list)

    def matches(self, title: str) -> bool:
        """시세 계산·탐지에 쓸 수 있는 제목인지 (필수 단어 모두 포함 + 제외어 없음)."""
        t = _norm(title)
        if any(_norm(w) in t for w in self.exclude if w):
            return False
        return all(_norm(w) in t for w in self.must if w)


def load_rules(cfg: dict | None = None) -> list[KeywordRule]:
    cfg = cfg if cfg is not None else load_keywords()
    common = list(cfg.get("common_exclude") or [])
    rules = []
    for cat in cfg.get("categories") or []:
        for kw in cat.get("keywords") or []:
            if isinstance(kw, str):
                kw = {"keyword": kw}
            word = kw["keyword"].strip()
            rules.append(KeywordRule(
                keyword=word,
                category=cat.get("name", "기타"),
                must=list(kw.get("must") or word.split()),
                exclude=common + list(kw.get("exclude") or []),
            ))
    return rules


def rule_for(keyword: str, rules: list[KeywordRule] | None = None) -> KeywordRule:
    for r in rules if rules is not None else load_rules():
        if r.keyword == keyword:
            return r
    return KeywordRule(keyword=keyword, category="기타", must=keyword.split())


def _split_words(text: str) -> list[str]:
    return [w.strip() for w in text.replace("，", ",").split(",") if w.strip()]


def add_keyword(category: str, keyword: str, must: str = "", exclude: str = "") -> None:
    cfg = load_keywords()
    keyword = keyword.strip()
    if not keyword:
        raise ValueError("키워드를 입력하세요")
    if any(r.keyword == keyword for r in load_rules(cfg)):
        raise ValueError(f"이미 있는 키워드입니다: {keyword}")
    cats = cfg.setdefault("categories", [])
    cat = next((c for c in cats if c.get("name") == category), None)
    if cat is None:
        cat = {"name": category.strip() or "기타", "keywords": []}
        cats.append(cat)
    entry: dict = {"keyword": keyword}
    if _split_words(must):
        entry["must"] = _split_words(must)
    if _split_words(exclude):
        entry["exclude"] = _split_words(exclude)
    cat.setdefault("keywords", []).append(entry)
    save_yaml("keywords.yaml", cfg, HEADER)


def remove_keyword(keyword: str) -> None:
    cfg = load_keywords()
    for cat in cfg.get("categories") or []:
        cat["keywords"] = [k for k in cat.get("keywords") or []
                           if (k if isinstance(k, str) else k.get("keyword")) != keyword]
    cfg["categories"] = [c for c in cfg.get("categories") or [] if c.get("keywords")]
    save_yaml("keywords.yaml", cfg, HEADER)
