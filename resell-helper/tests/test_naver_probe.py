from tools.naver_probe import DAANGN_RE, ago_minutes, clean


def test_helpers():
    assert DAANGN_RE.match("https://www.daangn.com/kr/buy-sell/%EC%97%90%EC%96%B4%ED%8C%9F3-cd8r8ec4u48g/")
    assert not DAANGN_RE.match("https://m.bunjang.co.kr/products/1")
    assert clean("<b>에어팟</b> 3세대 &amp; 케이스") == "에어팟 3세대 & 케이스"
    assert ago_minutes("연수구 · 끌올 3시간 전") == 180 and ago_minutes("가격 45,000원") is None
