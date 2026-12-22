from core.screening import screen

RULES = {
    "reject": ["고장", "날라간", "충전이안", "가품"],
    "caution": ["기스", "카톡", "선입금"],
    "negation": ["없", "전혀"],
}


def v(title, desc=None, cond=None):
    return screen(title, desc, cond, RULES).verdict


def test_reject_and_caution():
    assert v("앞대가리 날라간 애플펜슬 2세대") == "제외"
    assert v("에어팟 3세대", "충전이 안 돼서 무선으로만 충전") == "제외"
    assert v("에어팟 3세대", "생활기스 조금 있어요") == "주의"
    assert v("에어팟 3세대", "카톡으로 연락주세요") == "주의"
    assert v("에어팟 3세대", "깨끗합니다") == "적합"


def test_negation_is_ignored():
    assert v("에어팟 3세대", "고장 없이 잘 됩니다. 기스 전혀 없어요") == "적합"
    assert v("에어팟 3세대", "하자 고장 없음, 그런데 한쪽 고장 났어요") == "제외"
    # 다른 구절의 '없'은 부정으로 보지 않는다
    assert v("에어팟 3세대", "기스 있어요, 하자 없음") == "주의"
    assert v("에어팟 3세대", "기스\n없음") == "주의"


def test_seller_condition():
    assert v("에어팟 3세대", "", "HEAVILY_USED") == "주의"
    assert v("에어팟 3세대", "", "DAMAGED") == "제외"


def test_reason_mentions_missing_description():
    r = screen("에어팟 3세대", None, None, RULES)
    assert r.verdict == "적합" and "확인 못 함" in r.reason
