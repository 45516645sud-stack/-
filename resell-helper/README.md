# 리셀 도우미

중고거래 사이트에서 시세보다 싼 매물을 찾아 텔레그램으로 알려 주는 개인용 도구입니다.
화면은 FastAPI 웹사이트라서 PC 브라우저와 폰 모두에서 쓸 수 있습니다.

## 내 PC에서 실행

```bash
pip install -r requirements.txt
cp .env.example .env        # 텔레그램·AI 키, 로그인 비밀번호 입력
uvicorn web.main:app --reload
```

브라우저에서 http://localhost:8000 을 엽니다. `.env`에 `APP_PASSWORD`가 비어 있으면 로그인 없이
이 PC에서만 열립니다.

터미널에서 쓰는 명령:

| 명령 | 하는 일 |
|---|---|
| `python -m core.db` | DB와 테이블 만들기 |
| `python -m collectors.bunjang "에어팟 3세대"` | 키워드 하나 수집 |
| `python -m core.detector` | 시세 계산 + 후보 매물 출력 |
| `python -m core.pipeline` | [조사 시작] 버튼과 같은 전체 흐름 |
| `python -m core.watcher` | 감시 중인 매물 한 번 확인 |
| `python -m pytest` | 테스트 |

## 매물 판별과 AI

- 후보 매물은 상세 설명까지 받아와서 **단어 규칙**으로 적합/주의/제외를 판정합니다.
  단어는 `config/screening.yaml` 또는 웹의 [설정] → "매물 판별 단어"에서 고칩니다. "하자 없음"처럼 뒤에 부정어가 오면 무시합니다.
- **제외**된 매물은 목록과 알림에서 빠지고, 조사 화면의 "제외된 N건 보기"에서 확인할 수 있습니다.
- [게시글 쓰기]는 기본 틀로 초안을 만들고, 본문에 "대표 이미지입니다. 실물 사진과 상태는 채팅으로 보내드려요."를 항상 넣습니다.
- **AI 켜기:** `.env`에 `ANTHROPIC_API_KEY=...`를 넣고 서버를 다시 켜면, 규칙을 통과한 매물을 AI가 한 번 더 보고
  [AI로 쓰기] 버튼이 생깁니다. (API 키 대신 `ant auth login   # or set ANTHROPIC_API_KEY, ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart`
  로그인도 SDK가 인식하지만, 이 프로그램은 `ANTHROPIC_API_KEY`가 있을 때만 AI를 켭니다.)
  모델·호출 수 제한은 `config/settings.yaml`의 `ai:` 항목에서 바꿉니다. 기본 모델 `claude-opus-5-6`은 데이터 30일 보관이 필요한 모델입니다.

## 원본 매물 감시

조사 화면에서 [감시 등록]을 누르고 [감시] 화면에 내 판매글 링크를 넣어 두면, 웹 서버가 켜져 있는 동안
설정한 주기(기본 4분)마다 원본 매물을 확인합니다. 예약중·판매완료·삭제(숨김)로 바뀌면 텔레그램으로 한 번 알리고
모든 화면 맨 위에 빨간 경고 띠를 띄웁니다. 내 글을 내린 뒤 [내 글 내렸어요]를 누르면 감시가 끝납니다.

- **서버가 꺼져 있으면 확인하지 않습니다.** 감시가 필요한 동안에는 집 PC나 서버에서 계속 켜 두세요.
- 번개장터가 403/429로 막으면 30분 쉬고 알립니다. 감시 주기는 [설정]에서 바꿉니다(3~5분 권장).

## 폴더 구조

```
collectors/   사이트별 수집기 (사이트가 바뀌면 여기만 고침)
core/         DB, 시세·순이익, 저평가 탐지, 판별(screening·ai), 알림, 감시(watcher), 전체 흐름(pipeline)
web/          웹사이트
  main.py       앱 생성, 로그인 검사, 세션
  auth.py       비밀번호 로그인 (5회 실패 시 10분 잠금)
  jobs.py       [조사 시작]을 백그라운드로 실행하고 진행률 보관
  queries.py    화면·API가 같이 쓰는 조회
  routes/pages.py  HTML 화면 (조사 / 감시 / 설정 / 게시글 쓰기)
  routes/api.py    JSON API (/api/survey, /api/deals, /api/stats, /api/watch)
  templates/ static/   화면 틀과 스타일 (모바일 우선, 홈 화면에 추가 가능)
config/       keywords.yaml, settings.yaml (웹의 [설정]에서도 수정)
deploy/       서버 배포용 docker-compose, Caddy(HTTPS) 설정
```

## 서버에 올려서 폰으로 접속하기

### 방법 A — 클라우드 서버 + 도메인 (어디서나 접속)

1. 리눅스 서버(가능하면 서울 리전)를 하나 만들고 Docker를 설치합니다.
2. 도메인의 DNS A 레코드를 서버 IP로 지정합니다.
3. 서버에서 저장소를 받은 뒤:
   ```bash
   cd resell-helper
   cp .env.example .env            # APP_PASSWORD는 길게, SECRET_KEY도 반드시 입력
   cp deploy/.env.example deploy/.env   # DOMAIN=내도메인
   cd deploy && docker compose up -d --build
   ```
4. 폰에서 `https://내도메인` 접속 → 로그인 → 브라우저 메뉴의 "홈 화면에 추가"를 누르면 앱처럼 쓸 수 있습니다.

Caddy가 HTTPS 인증서를 자동으로 받습니다. 앱(8000번 포트)은 밖으로 직접 열지 않습니다.

### 방법 B — 집 PC에서 돌리고 Tailscale로 접속 (도메인·서버 비용 없음)

PC와 폰에 [Tailscale](https://tailscale.com)을 설치해 같은 계정으로 로그인하고, PC에서
`HOST=0.0.0.0 python -m web` 로 실행한 뒤 폰에서 `http://PC의-tailscale-IP:8000` 으로 접속합니다.
인터넷에 공개되지 않아 더 안전합니다. 이 경우에도 `APP_PASSWORD`는 설정하세요.

### 꼭 지킬 것

- **서버 프로세스는 1개**로 실행합니다(`--workers 1`). 조사 진행 상황과 7단계 감시 작업이 메모리에 있습니다.
- `data/`(DB)와 `config/`(키워드·기준값)는 서버 폴더에 연결돼 있어 재배포해도 남습니다. 가끔 백업하세요.
- `.env`, `deploy/.env`는 깃에 올라가지 않습니다.
