from core import db
from core.detector import find_deals
from core.keywords import KeywordRule
from core.pricing import (BASIS_SELLING, BASIS_SOLD, expected_profit, market_price,
                          trimmed, update_price_stats)

CFG = {
    "profit": {"min_profit": 10000, "scam_ratio": 0.40},
    "pricing": {"min_samples": 5, "trim_ratio": 0.10, "window_days": 30},
    "sites": {"bunjang": {"shipping_fee": 4000, "fee_rate": 0.035}},
}
RULE = KeywordRule("에어팟 3세대", "이어폰", must=["에어팟", "3세대"], exclude=["프로", "케이스", "본체"])


def test_trimmed_drops_outliers():
    assert trimmed(list(range(1, 11)), 0.10) == list(range(2, 10))
    assert trimmed([5, 6], 0.10) == [5, 6]


def test_market_price_fallbacks():
    assert market_price("k", [1, 2, 3, 4, 5], []).basis == BASIS_SOLD
    mp = market_price("k", [1, 2], [10, 20, 30, 40, 50])
    assert (mp.basis, mp.median_price) == (BASIS_SELLING, 30)
    assert market_price("k", [1], [1, 2]) is None


def test_expected_profit_formula():
    # 95,000 − 65,000 − 4,000 − 95,000×0.035(3,325) = 22,675
    assert expected_profit(95000, 65000, 4000, 0.035) == 22675


def test_rule_matching_ignores_spaces():
    assert RULE.matches("애플 에어팟3세대 풀박스")
    assert not RULE.matches("에어팟 프로 3세대")
    assert not RULE.matches("에어팟 3세대 본체만")
    assert not RULE.matches("에어팟 2세대")


def _add(conn, sid, title, price, status="판매중"):
    db.upsert_listing(conn, dict(source="bunjang", source_id=str(sid), keyword=RULE.keyword,
                                 title=title, price=price, status=status, url=f"https://x/{sid}"))


def test_detector_end_to_end(tmp_path):
    p = db.init_db(tmp_path / "t.db")
    with db.session(p) as c:
        for i, price in enumerate([90000, 95000, 100000, 95000, 98000, 92000]):
            _add(c, i, "에어팟 3세대 정품", price, "판매완료")
        _add(c, 100, "에어팟 프로 3세대", 10000, "판매완료")   # 다른 모델 → 시세에서 제외
        _add(c, 10, "에어팟 3세대 급처", 65000)              # 순이익 충분
        _add(c, 11, "에어팟 3세대", 88000)                   # 순이익 부족
        _add(c, 12, "에어팟 3세대 싸게", 30000)              # 미끼 의심
        _add(c, 13, "에어팟 3세대 케이스", 5000)             # 제외어
        stats = update_price_stats(c, [RULE], CFG)
        assert stats[RULE.keyword].median_price == 95000
        deals = find_deals(c, [RULE], CFG)
    assert [d.title for d in deals] == ["에어팟 3세대 싸게", "에어팟 3세대 급처"]
    assert deals[0].scam_suspect and not deals[1].scam_suspect
    assert deals[1].expected_profit == 22675
