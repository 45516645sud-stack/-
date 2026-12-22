"""HTML 화면."""
from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from core import ai, db
from core.config import settings, update_setting
from core.judging import rescreen
from core.watcher import watch_service
from core.screening import CONDITION_LABELS
from core.screening import load_rules as load_screening
from core.screening import save_rules as save_screening
from core.keywords import add_keyword, load_rules, remove_keyword
from web import auth, queries
from web.jobs import survey_job

templates = Jinja2Templates(directory=Path(__file__).resolve().parent.parent / "templates")
templates.env.filters["won"] = lambda v: "-" if v is None else f"{int(v):,}원"
router = APIRouter()

SOURCE_NAMES = {"bunjang": "번개장터", "daangn": "당근"}
templates.env.globals["source_name"] = lambda s: SOURCE_NAMES.get(s, s)
templates.env.globals["ai_enabled"] = ai.enabled
templates.env.globals["REQUIRED_SENTENCE"] = ai.REQUIRED_SENTENCE


def flash(request: Request, msg: str, kind: str = "ok") -> None:
    request.session.setdefault("flash", []).append([kind, msg])


def render(request: Request, name: str, **ctx) -> HTMLResponse:
    messages = request.session.pop("flash", [])
    alerts = []
    if request.url.path != "/login":
        with db.session() as conn:
            alerts = queries.watch_alerts(conn)
    return templates.TemplateResponse(request, name, {"messages": messages, "watch_alerts": alerts, **ctx})


def back(url: str) -> RedirectResponse:
    return RedirectResponse(url, status_code=303)


# ---- 로그인 -------------------------------------------------------------
@router.get("/login")
def login_page(request: Request):
    if not auth.password():
        return render(request, "login.html", no_password=True)
    return render(request, "login.html", no_password=False)


@router.post("/login")
def login(request: Request, password: str = Form("")):
    if auth.check_login(request, password):
        return back("/")
    msg = ("로그인 시도가 너무 많아 10분간 잠겼습니다." if auth.is_locked(auth.client_ip(request))
           else "비밀번호가 맞지 않습니다.")
    flash(request, msg, "err")
    return back("/login")


@router.post("/logout")
def logout(request: Request):
    request.session.clear()
    return back("/login")


# ---- 메인: 조사 버튼 + 결과 -----------------------------------------------
@router.get("/")
def index(request: Request, show: str = ""):
    excluded = show == "excluded"
    with db.session() as conn:
        deals = queries.deals(conn, excluded=excluded)
        stats = queries.price_stats(conn)
        n_excluded = queries.excluded_count(conn)
    return render(request, "index.html", deals=deals, stats=stats, excluded=excluded,
                  n_excluded=n_excluded, job=survey_job.snapshot(), cfg=settings())


# ---- 키워드·기준값 관리 ----------------------------------------------------
@router.get("/keywords")
def keywords_page(request: Request):
    rules = load_rules()
    categories = sorted({r.category for r in rules})
    return render(request, "keywords.html", rules=rules, categories=categories, cfg=settings(),
                  screening=load_screening())


def _words(text: str) -> list[str]:
    seen, out = set(), []
    for w in text.replace("\n", ",").replace("，", ",").split(","):
        w = w.strip()
        if w and w not in seen:
            seen.add(w)
            out.append(w)
    return out


@router.post("/screening")
def screening_save(request: Request, reject: str = Form(""), caution: str = Form("")):
    save_screening(_words(reject), _words(caution))
    with db.session() as conn:
        c = rescreen(conn)
    flash(request, f"판별 단어를 저장하고 후보를 다시 판정했습니다 — 적합 {c['적합']} · 주의 {c['주의']} · 제외 {c['제외']}")
    return back("/keywords")


@router.post("/keywords/add")
def keywords_add(request: Request, category: str = Form(...), keyword: str = Form(...),
                 must: str = Form(""), exclude: str = Form("")):
    try:
        add_keyword(category, keyword, must, exclude)
        flash(request, f"'{keyword.strip()}' 추가했습니다. 다음 조사부터 수집합니다.")
    except ValueError as e:
        flash(request, str(e), "err")
    return back("/keywords")


@router.post("/keywords/delete")
def keywords_delete(request: Request, keyword: str = Form(...)):
    remove_keyword(keyword)
    flash(request, f"'{keyword}' 삭제했습니다.")
    return back("/keywords")


@router.post("/settings")
def settings_save(request: Request, min_profit: int = Form(...),
                  bunjang_shipping: int = Form(...), bunjang_fee_pct: float = Form(...),
                  watch_interval: int = Form(4)):
    if min_profit < 0 or bunjang_shipping < 0 or not 0 <= bunjang_fee_pct < 100 or not 1 <= watch_interval <= 60:
        flash(request, "값을 다시 확인해 주세요.", "err")
        return back("/keywords")
    update_setting("profit", "min_profit", min_profit)
    update_setting("sites.bunjang", "shipping_fee", bunjang_shipping)
    update_setting("sites.bunjang", "fee_rate", round(bunjang_fee_pct / 100, 4))
    update_setting("watcher", "interval_min", watch_interval)
    watch_service.reschedule(watch_interval)
    flash(request, "기준값을 저장했습니다. 순이익은 다음 조사 때 다시 계산됩니다.")
    return back("/keywords")


# ---- 감시 목록 -------------------------------------------------------------
@router.get("/watch")
def watch_page(request: Request):
    with db.session() as conn:
        items = queries.watch_list(conn)
    return render(request, "watch.html", items=items, svc=watch_service.snapshot())


@router.post("/watch/check")
def watch_check(request: Request):
    r = watch_service.run_once(force=True)
    if r is None:
        flash(request, watch_service.last_error or "이미 확인 중입니다. 잠시 후 다시 보세요.", "err")
    else:
        changed = ", ".join(f"{t[:15]} → {new}" for t, _old, new in r["changed"]) or "바뀐 매물 없음"
        flash(request, f"{r['checked']}건 확인 · {changed}" + (f" · 오류 {len(r['errors'])}건" if r["errors"] else ""))
    return back("/watch")


@router.post("/watch/{listing_id}/ack")
def watch_ack(request: Request, listing_id: int):
    """경고 확인: 내 글을 내렸으면 감시에서 뺀다."""
    with db.session() as conn:
        conn.execute("DELETE FROM watch WHERE listing_id = ?", (listing_id,))
    flash(request, "내 글을 내린 것으로 보고 감시에서 뺐습니다.")
    return back("/watch")


@router.post("/watch/{listing_id}")
def watch_add(request: Request, listing_id: int):
    with db.session() as conn:
        row = queries.listing(conn, listing_id)
        if row:
            conn.execute("INSERT OR IGNORE INTO watch (listing_id, last_status) VALUES (?, ?)",
                         (listing_id, row["status"]))
            flash(request, "감시 목록에 넣었습니다. 내 게시글 링크를 입력해 두세요.")
    return back("/watch")


@router.post("/watch/{listing_id}/post-url")
def watch_post_url(request: Request, listing_id: int, my_post_url: str = Form("")):
    url = my_post_url.strip()
    if url and not url.startswith(("http://", "https://")):
        flash(request, "링크는 http:// 또는 https:// 로 시작해야 합니다.", "err")
        return back("/watch")
    with db.session() as conn:
        conn.execute("UPDATE watch SET my_post_url = ? WHERE listing_id = ?", (url or None, listing_id))
    flash(request, "내 게시글 링크를 저장했습니다.")
    return back("/watch")


@router.post("/watch/{listing_id}/delete")
def watch_delete(request: Request, listing_id: int):
    with db.session() as conn:
        conn.execute("DELETE FROM watch WHERE listing_id = ?", (listing_id,))
    flash(request, "감시를 해제했습니다.")
    return back("/watch")


# ---- 게시글 쓰기 -----------------------------------------------------------
def _draft_defaults(row: dict) -> dict:
    market = row.get("market_price") or row["price"]
    return {
        "product": row["keyword"],
        "price": max(1000, int(market) // 1000 * 1000),
        "condition": CONDITION_LABELS.get(row.get("condition") or "", ""),
        "components": "",
        "shipping": "택배 (택배비 포함)",
        "memo": "",
    }


@router.get("/draft/{listing_id}")
def draft_page(request: Request, listing_id: int):
    with db.session() as conn:
        row = queries.listing(conn, listing_id)
    if not row:
        flash(request, "매물을 찾을 수 없습니다.", "err")
        return back("/")
    return render(request, "draft.html", item=row, form=_draft_defaults(row), draft=None)


@router.post("/draft/{listing_id}")
def draft_make(request: Request, listing_id: int, product: str = Form(...), price: int = Form(...),
               condition: str = Form(""), components: str = Form(""), shipping: str = Form("택배"),
               memo: str = Form(""), mode: str = Form("template")):
    with db.session() as conn:
        row = queries.listing(conn, listing_id)
    if not row:
        return back("/")
    form = dict(product=product, price=price, condition=condition, components=components,
                shipping=shipping, memo=memo)
    if mode == "ai" and ai.enabled():
        draft = ai.ai_post(**form, source_description=row.get("description"))
        if draft.get("error"):
            flash(request, "AI 초안을 만들지 못해 기본 틀로 보여드립니다.", "err")
    else:
        draft = ai.template_post(**form)
    return render(request, "draft.html", item=row, form=form, draft=draft)
