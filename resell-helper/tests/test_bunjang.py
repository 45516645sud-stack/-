from collectors.bunjang import parse_detail, parse_search


def _payload(items, cursor="c2"):
    return {"data": {"responses": {"mainGrid": {"searchResponse": {
        "data": items, "cursor": cursor, "totalCount": 99}}}}}


def test_parse_search_skips_ads_and_maps_status():
    items = [
        {"pid": 1, "name": "에어팟 3세대 풀박스", "price": 90000, "status": "SELLING",
         "ad": False, "type": "PRODUCT", "updatedAt": "2026-12-18T06:32:55Z"},
        {"pid": 2, "name": "에어팟 3세대", "price": 80000, "status": "SOLD_OUT",
         "ad": False, "type": "PRODUCT"},
        {"pid": 3, "name": "광고", "price": 9900, "status": "SELLING", "ad": True, "type": "PRODUCT"},
        {"name": "네이버 광고", "price": 181790, "type": "EXT_AD"},
        {"pid": 4, "name": "가격 0", "price": 0, "status": "SELLING", "ad": False, "type": "PRODUCT"},
    ]
    out, cursor, total = parse_search(_payload(items), "에어팟 3세대")
    assert [(i.source_id, i.status) for i in out] == [("1", "판매중"), ("2", "판매완료")]
    assert out[0].url == "https://m.bunjang.co.kr/products/1"
    assert cursor == "c2" and total == 99


def test_parse_search_empty_structure():
    assert parse_search({}, "x") == ([], None, None)


def test_parse_detail():
    assert parse_detail({"errorCode": "ERR_DELETED_PRODUCT"}) == {"status": "삭제됨"}
    assert parse_detail({"errorCode": "ERR_NOT_HIDDEN_PRODUCT_OWNER"}) == {"status": "삭제됨"}
    d = parse_detail({"data": {"product": {"saleStatus": "RESERVED", "name": "a", "price": 1,
                                           "description": " 상태 좋음 ", "trades": []}}})
    assert d["status"] == "예약중" and d["description"] == "상태 좋음"


def test_hidden_product_403_is_not_a_block(monkeypatch):
    import httpx
    import pytest

    from collectors.base import BlockedError
    from collectors.http import PoliteClient

    def handler(request):
        if "hidden" in request.url.path:
            return httpx.Response(403, json={"errorCode": "ERR_NOT_HIDDEN_PRODUCT_OWNER"})
        return httpx.Response(403, text="Forbidden")

    c = PoliteClient("test")
    c.delay = (0, 0)
    c.client = httpx.Client(transport=httpx.MockTransport(handler))
    assert c.get("https://x/hidden", ok_error_codes=("ERR_NOT_HIDDEN_PRODUCT_OWNER",)).status_code == 403
    with pytest.raises(BlockedError):
        c.get("https://x/other", ok_error_codes=("ERR_NOT_HIDDEN_PRODUCT_OWNER",))
