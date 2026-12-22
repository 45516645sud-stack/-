"""네이버 검색 API로 당근 매물 링크가 잡히는지, 얼마나 늦게 잡히는지 확인하는 실험 스크립트.

당근 사이트에는 접속하지 않는다(봇 차단). 네이버 공식 검색 API만 호출한다.

준비: 네이버 개발자센터(developers.naver.com)에서 애플리케이션 등록 → '검색' API 선택 →
      Client ID / Client Secret 발급 후 .env 에
        NAVER_CLIENT_ID=...
        NAVER_CLIENT_SECRET=...
      (클라우드 세션에서는 환경 설정의 Network secrets에 넣어도 된다: 그때는 값이 없어도 동작)

실행: python -m tools.naver_probe            # 키워드 전부 1회 검색, 결과를 DB에 기록
      python -m tools.naver_probe --report   # 지금까지 기록으로 발견 속도 요약

여러 번(예: 30분마다 하루) 돌리면 '새 당근 매물이 검색에 얼마나 자주·늦게 잡히는지' 알 수 있다.
"""
from __future__ import annotations

import argparse
import html
import os
import re
import sqlite3
import time
from datetime import datetime

import httpx

from core import db
from core.keywords import load_rules

API = "https://openapi.naver.com/v1/search/webkr.json"
DAANGN_RE = re.compile(r"https?://(?:www\.)?daangn\.com/kr/buy-sell/[^\s\"'<>]+")
AGO_RE = re.compile(r"(\d+)\s*(분|시간|일)\s*전")
TAG_RE = re.compile(r"<[^>]+>")

SCHEMA = """CREATE TABLE IF NOT EXISTS naver_seen (
    link TEXT PRIMARY KEY, keyword TEXT, title TEXT, description TEXT,
    first_seen TEXT NOT NULL, last_seen TEXT NOT NULL, times_seen INTEGER NOT NULL DEFAULT 1,
    ago_minutes INTEGER   -- 설명문에 'N분/시간/일 전'이 있으면 첫 발견 때의 값(분)
)"""


def clean(s: str) -> str:
    return html.unescape(TAG_RE.sub("", s or "")).strip()


def ago_minutes(text: str) -> int | None:
    m = AGO_RE.search(text)
    if not m:
        return None
    n, unit = int(m.group(1)), m.group(2)
    return n * {"분": 1, "시간": 60, "일": 1440}[unit]


def search(client: httpx.Client, query: str, start: int = 1) -> dict:
    headers = {}
    if os.getenv("NAVER_CLIENT_ID"):
        headers = {"X-Naver-Client-Id": os.environ["NAVER_CLIENT_ID"],
                   "X-Naver-Client-Secret": os.environ.get("NAVER_CLIENT_SECRET", "")}
    r = client.get(API, params={"query": query, "display": 100, "start": start}, headers=headers)
    if r.status_code != 200:
        raise RuntimeError(f"네이버 API {r.status_code}: {r.text[:200]}")
    return r.json()


def probe(queries_per_keyword: tuple[str, ...] = ("{kw} 당근", "{kw} site:daangn.com")) -> None:
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with db.session(db.init_db()) as conn, httpx.Client(timeout=15) as client:
        conn.execute(SCHEMA)
        for rule in load_rules():
            found, new, total = set(), 0, 0
            for q in queries_per_keyword:
                data = search(client, q.format(kw=rule.keyword))
                total += len(data.get("items", []))
                for it in data.get("items", []):
                    link = it.get("link", "")
                    if not DAANGN_RE.match(link) or link in found:
                        continue
                    found.add(link)
                    title, desc = clean(it.get("title", "")), clean(it.get("description", ""))
                    cur = conn.execute(
                        """INSERT INTO naver_seen (link, keyword, title, description, first_seen, last_seen, ago_minutes)
                           VALUES (?, ?, ?, ?, ?, ?, ?)
                           ON CONFLICT (link) DO UPDATE SET last_seen = excluded.last_seen,
                             times_seen = naver_seen.times_seen + 1""",
                        (link, rule.keyword, title, desc, now, now, ago_minutes(f"{title} {desc}")))
                    new += cur.rowcount == 1 and conn.execute(
                        "SELECT first_seen FROM naver_seen WHERE link=?", (link,)).fetchone()[0] == now
                time.sleep(1)
            print(f"[{rule.keyword}] 검색 결과 {total}건 중 당근 매물 {len(found)}건 (처음 본 것 {new}건)")
            for link in list(found)[:3]:
                row = conn.execute("SELECT title, description FROM naver_seen WHERE link=?", (link,)).fetchone()
                print(f"   - {row[0][:40]} | {row[1][:60]}\n     {link}")
        conn.commit()


def report() -> None:
    with db.session(db.init_db()) as conn:
        conn.execute(SCHEMA)
        runs = conn.execute("SELECT COUNT(DISTINCT first_seen), MIN(first_seen), MAX(last_seen) FROM naver_seen").fetchone()
        print(f"기록: 실행 {runs[0]}회 분량, {runs[1]} ~ {runs[2]}")
        for r in conn.execute("""SELECT keyword, COUNT(*) n, SUM(first_seen > (SELECT MIN(first_seen) FROM naver_seen)) later
                                 FROM naver_seen GROUP BY keyword"""):
            print(f"  {r[0]}: 당근 링크 {r[1]}개, 첫 실행 이후 새로 잡힌 것 {r[2]}개")
        agos = [r[0] for r in conn.execute("SELECT ago_minutes FROM naver_seen WHERE ago_minutes IS NOT NULL")]
        if agos:
            agos.sort()
            print(f"  설명문의 'N분 전' 기준 지연: 중앙값 {agos[len(agos)//2]}분, 최소 {agos[0]}분, 최대 {agos[-1]}분 ({len(agos)}건)")
        else:
            print("  설명문에 게시 시각 표현이 없어 지연을 직접 잴 수 없음 → 링크를 폰에서 열어 'N시간 전'을 확인해야 함")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--report", action="store_true")
    args = ap.parse_args()
    report() if args.report else probe()
