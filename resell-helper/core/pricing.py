"""시세 계산과 순이익 계산.

시세 = 같은 키워드의 판매완료 매물 가격 중앙값(상·하위 trim_ratio 제거).
판매완료 표본이 min_samples 미만이면 판매중 매물로 계산하고 '판매중(참고용)'으로 표시.
그것도 부족하면 시세를 내지 않는다(None).

실행: python -m core.pricing   → DB의 키워드별 시세 갱신·출력
"""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from statistics import median

from core.config import settings
from core.keywords import KeywordRule, load_rules

BASIS_SOLD = "판매완료"
BASIS_SELLING = "판매중(참고용)"


@dataclass
class MarketPrice:
    keyword: str
    median_price: int
    sample_count: int
    basis: str


def trimmed(prices: list[int], ratio: float) -> list[int]:
    s = sorted(prices)
    k = int(len(s) * ratio)
    return s[k: len(s) - k] if k and len(s) - 2 * k > 0 else s


def market_price(keyword: str, sold: list[int], selling: list[int], *,
                 min_samples: int = 5, trim_ratio: float = 0.10) -> MarketPrice | None:
    for prices, basis in ((sold, BASIS_SOLD), (selling, BASIS_SELLING)):
        if len(prices) >= min_samples:
            t = trimmed(prices, trim_ratio)
            return MarketPrice(keyword, int(median(t)), len(prices), basis)
    return None


def site_costs(source: str, cfg: dict | None = None) -> tuple[int, float]:
    site = (cfg or settings()).get("sites", {}).get(source, {})
    return int(site.get("shipping_fee", 0)), float(site.get("fee_rate", 0.0))


def expected_profit(market: int, buy_price: int, shipping_fee: int, fee_rate: float) -> int:
    """예상 순이익 = 시세 − 구매가 − 택배비 − (시세 × 판매 수수료율)"""
    return round(market - buy_price - shipping_fee - market * fee_rate)


def update_price_stats(conn: sqlite3.Connection, rules: list[KeywordRule] | None = None,
                       cfg: dict | None = None) -> dict[str, MarketPrice | None]:
    """DB의 매물로 키워드별 시세를 다시 계산해 price_stats에 저장."""
    cfg = cfg or settings()
    pc = cfg.get("pricing", {})
    min_samples = int(pc.get("min_samples", 5))
    trim_ratio = float(pc.get("trim_ratio", 0.10))
    window = int(pc.get("window_days", 30))
    out: dict[str, MarketPrice | None] = {}
    for rule in rules if rules is not None else load_rules():
        rows = conn.execute(
            """SELECT title, price, status FROM listings
               WHERE keyword = ? AND collected_at >= datetime('now', 'localtime', ?)""",
            (rule.keyword, f"-{window} days"),
        ).fetchall()
        ok = [r for r in rows if rule.matches(r["title"])]
        sold = [r["price"] for r in ok if r["status"] == "판매완료"]
        selling = [r["price"] for r in ok if r["status"] in ("판매중", "예약중")]
        mp = market_price(rule.keyword, sold, selling, min_samples=min_samples, trim_ratio=trim_ratio)
        out[rule.keyword] = mp
        if mp:
            conn.execute(
                """INSERT INTO price_stats (keyword, median_price, sample_count, basis, updated_at)
                   VALUES (?, ?, ?, ?, datetime('now', 'localtime'))
                   ON CONFLICT (keyword) DO UPDATE SET median_price = excluded.median_price,
                     sample_count = excluded.sample_count, basis = excluded.basis,
                     updated_at = excluded.updated_at""",
                (mp.keyword, mp.median_price, mp.sample_count, mp.basis),
            )
        else:
            conn.execute("DELETE FROM price_stats WHERE keyword = ?", (rule.keyword,))
    return out


if __name__ == "__main__":
    from core import db

    with db.session(db.init_db()) as conn:
        for kw, mp in update_price_stats(conn).items():
            if mp:
                print(f"{kw}: 시세 {mp.median_price:,}원 (표본 {mp.sample_count}개, {mp.basis})")
            else:
                print(f"{kw}: 표본 부족 — 건너뜀")
