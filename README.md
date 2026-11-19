# 가게 홍보 글 자동 발행

카페 한 곳의 홍보 글을 **네이버 블로그 · 티스토리 · 인스타그램**에 자동으로 올립니다.
가게 정보(`shop.yaml`)와 사진, 미리 써 둔 글만 있으면 **PC 없이 GitHub 이 대신 돌립니다**(공개 저장소면 무료).

> **휴대폰으로만 운영한다면 → [docs/휴대폰으로_운영하기.md](docs/휴대폰으로_운영하기.md)** (기본 설정이 이 방식입니다)

```
가게 정보 + 사진 + 글 창고(미리 써 둔 글)
   ↓
글 형식 고르기   추천 메뉴 → 감성 한 줄 → 카페 이야기 → 방문 안내 → (다시 처음)
   ↓
발행 전 검사     가게 정보에 없는 가격·시간·할인이 나오면 올리지 않음
   ↓
인스타그램       GitHub 이 공식 API 로 자동 발행
네이버·티스토리   글과 사진을 메일로 → 휴대폰 앱에 붙여 넣어 발행 (반자동)
   ↓
기록 + 실패하면 메일
```

## 먼저 알아둘 것

| | 방식 | 어디서 도나 | 필요한 것 |
|---|---|---|---|
| 인스타그램 | Meta 공식 API | GitHub(클라우드) | **프로페셔널 계정**, 액세스 토큰 |
| 네이버 블로그 | 반자동(메일) — 기본 | GitHub(클라우드) | 메일 설정. 발행은 휴대폰 앱에서 |
| 티스토리 | 반자동(메일) — 기본 | GitHub(클라우드) | 메일 설정. 발행은 휴대폰 앱에서 |

- **네이버·티스토리는 공식 글쓰기 API 가 없습니다**(네이버 2020년, 티스토리 2024년 종료). 그래서 기본은 반자동
  (`mode: manual`)입니다. 완전 자동으로 하려면 내 PC 의 브라우저를 조종하는 방식(`mode: publish`)을 쓸 수 있지만,
  PC 가 켜져 있어야 하고 아래 주의점이 있습니다.
- **(PC 방식) 네이버는 자동 글쓰기를 반기지 않습니다.** 자동으로 올린 글이 검색에서 밀리거나 보안문자가 뜰 수 있습니다.
  이 프로그램은 보안문자를 풀거나 자동화 흔적을 숨기지 않습니다 — 막히면 멈추고 알립니다.
- **(PC 방식) 화면 조종은 아직 실제 사이트에서 확인하지 못했습니다.** 테스트는 화면 구조를 흉내 낸 가짜 사이트로 했습니다.
  처음에는 `mode: draft` 로 돌려 보고, 버튼을 못 찾으면 `logs/debug/` 의 화면을 보고 `promo/channels/naver.py`·`tistory.py` 의 `SEL` 을 고칩니다.
- **인스타그램은 사진의 공개 주소가 필요합니다.** 변환한 사진(`media/`)을 GitHub 에 올려 그 주소를 씁니다.
  그래서 **이 저장소는 공개(public)** 여야 합니다. 비밀 값(.env)·로그인 정보·사진 원본은 올라가지 않습니다.
- **비용: 0원.** 글은 Claude Code 대화에서 미리 한두 달 치를 써서 **글 창고**(`drafts/`)에 넣어 두고, 프로그램은
  차례로 꺼내 올리기만 합니다. API 결제가 필요 없습니다. → [글 창고](#글-창고-0원)

## (PC 방식) 설치 — 윈도우 PC

휴대폰으로만 운영한다면 이 아래 PC 설치는 건너뛰고 [휴대폰으로_운영하기.md](docs/휴대폰으로_운영하기.md)를 보세요.

### 설치

```powershell
git clone https://github.com/<내 계정>/<저장소>.git
cd <저장소>
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
```

PC 에 크롬이 있으면 그걸 씁니다. 없으면 한 번만 `python -m playwright install chromium`.

## 설정

### 1. 가게 정보 — `shop.yaml`

메모장으로 열어 예시 값을 우리 가게 내용으로 바꿉니다. **글에는 여기 적힌 사실만 쓰입니다.**
메뉴의 `note`(맛·재료), `story`(가게 이야기), `strengths`(고집하는 것)를 자세히 적을수록 글이 풍부해집니다.

### 2. 사진 — `photos/`

휴대폰 사진을 그대로 넣습니다. 폴더·파일 이름이 태그가 됩니다. → [photos/README.md](photos/README.md)

```
photos/메뉴/아메리카노.jpg      ← 파일 이름을 메뉴 이름과 같게
photos/매장/창가 좌석.jpg
photos/외관/간판.jpg
```

### 3. 비밀 값 — `.env`

- `ANTHROPIC_API_KEY` — 필요 없습니다(`writer.source: api` 로 바꿀 때만)
- `INSTAGRAM_ACCESS_TOKEN` — [docs/인스타그램_설정.md](docs/인스타그램_설정.md)
- `SMTP_USER` · `SMTP_PASSWORD` · `EMAIL_TO` — 실패 알림 메일(선택). stock-report 에 쓰던 값 그대로.

### 4. 채널 켜기

`shop.yaml` 의 `channels` 에서 준비된 것부터 `enabled: true`.

```powershell
python -m promo login naver       # 브라우저가 열리면 직접 로그인 ('로그인 상태 유지' 꼭 켜기)
python -m promo login tistory
python -m promo check             # 전부 ✅ 면 준비 끝
```

비밀번호는 어디에도 저장하지 않습니다. 로그인 상태만 이 PC 의 `.browser/` 폴더에 남습니다.

## 처음 돌려 보기

```powershell
python -m promo stock                        # 글 창고에 남은 글
python -m promo preview                      # 다음에 올라갈 글 미리보기 (output/ 에, 올리지 않음)

# shop.yaml 에서 naver·tistory 의 mode 를 draft 로 두고
python -m promo run --force                  # 지금 한 편: 인스타그램 발행 + 블로그는 임시저장/비공개
```

블로그에 임시저장(네이버)·비공개 글(티스토리)이 제대로 들어갔으면 `mode: publish` 로 바꿉니다.

## 자동 실행 등록

```powershell
powershell -ExecutionPolicy Bypass -File scripts\register_task.ps1
```

매일 `schedule.time` 에 프로그램을 깨우고, 올리는 요일(`schedule.days`)인지는 프로그램이 판단합니다.
해제: 같은 명령 뒤에 `-Remove`.

## 글 형식 로테이션

올릴 때마다 형식이 바뀝니다. 같은 형식이 연달아 나오지 않습니다.

| 순서 | 형식 | 내용 |
|---|---|---|
| 1 | **오늘의 추천 메뉴** (`pick`) | `menu` 의 메뉴를 하나씩 돌아가며 추천. 그 메뉴 사진만 씀 |
| 2 | **감성 한 줄** (`feel`) | 읽는 사람이 공감할 짧은 글귀. 글감 12가지를 돌려 씀 |
| 3 | **카페 이야기** (`story`) | `strengths`·`story` 로 쓰는 가게 안쪽 이야기 |
| 4 | **방문 안내·소식** (`visit`) | 공간·오시는 길·영업시간·계절 이야기·이벤트 |

- 순서를 바꾸거나 빼기: `shop.yaml` 의 `formats: [pick, feel, story, visit]`
- 감성 글의 글감을 직접 정하기: `feel_themes`
- 새 이벤트를 `events` 에 적으면 차례와 상관없이 **바로 다음 글**로 알립니다. `until` 날짜가 지나면 자동으로 빠집니다.
- 주 3회(월·수·금)면 형식 4가지가 요일을 바꿔 가며 돕니다. 매일 올리려면 `schedule.days` 에 요일을 더하면 됩니다.

## 글 창고 (0원)

- 채우기: Claude Code 대화에서 **"글 창고 채워 줘"**. 가게 정보와 사진을 보고 형식별로 골고루 써서 `drafts/` 에 넣습니다.
  구독 안에서 하는 일이라 따로 돈이 들지 않습니다.
- 남은 글: `python -m promo stock`. **3편 이하로 남으면 메일**이 오고, 다 떨어지면 글이 올라가지 않습니다.
- 주 3회면 한 달에 13편쯤 씁니다. 두 달 치(26편)를 넣어 두면 두 달에 한 번만 채우면 됩니다.
- 가격·영업시간을 바꾸면: 옛 숫자가 적힌 글은 올리기 직전 검사에서 걸러져 건너뜁니다. 그때 다시 채워 달라고 하세요.
- 그때그때 새로 쓰게 하려면 `shop.yaml` 의 `writer.source: api` (유료, 글 한 편에 대략 100~300원).

## 발행 전 검사

사람이 확인하지 않고 올라가므로, 글에서 아래가 나오면 **올리지 않고** 건너뜁니다(창고의 글도 올리기 직전에 다시 검사).

- **가게 정보에 없는 숫자** — 틀린 가격·영업시간·전화번호, "20년 전통", "하루 100잔" 같은 지어낸 수치
- **할인·이벤트·무료·증정** — `events` 에 없으면
- **손님 후기인 척하는 말투** — "다녀왔어요", "내돈내산" (가게가 쓴 글이 후기처럼 보이면 소비자를 속이는 광고)
- **근거가 필요한 표현** — "1위", "최저가", 건강 효능 등 + `writer.banned_words`

주소·영업시간·전화번호는 AI 가 쓰지 않고 `shop.yaml` 값을 그대로 글 끝에 붙입니다.
검사는 그물이지 보증이 아닙니다. 가끔 `python -m promo status` 로 올라간 글을 읽어 보세요.

> 가게의 공식 계정이 아니라 **대신 홍보해 주는 계정**에 올린다면 `shop.yaml` 의 `ad_notice` 에 광고 표시 문구를 꼭 적으세요.

## 평소 쓰는 명령

```
python -m promo status              최근 글과 채널별 결과
python -m promo run --force         지금 한 편 올리기
python -m promo run --force --format pick --only instagram
python -m promo photos              사진 목록과 태그, 쓴 횟수
python -m promo photos --remove 이름  사진 빼기
python -m promo check               점검
```

## 문제가 생기면

| 증상 | 할 일 |
|---|---|
| `로그인이 풀렸습니다` | `python -m promo login naver` (또는 tistory) |
| `화면에서 '…' 을 찾지 못했습니다` | 사이트 화면이 바뀐 것. `logs/debug/` 의 화면(png)·HTML 을 보고 `SEL` 을 고침 |
| `❓ 올라갔는지 확인되지 않았습니다` | 블로그·인스타에서 직접 확인 → 올라갔으면 `python -m promo mark naver done`, 안 올라갔으면 `… retry` |
| 인스타그램 `토큰이 만료` | 토큰을 새로 받아 `.env` 에 (docs/인스타그램_설정.md) |
| 인스타그램 `사진 주소가 없습니다(404)` | 저장소가 비공개이거나 `git push` 가 안 됨 |
| 글이 안 올라옴 | `logs/` 의 이번 달 로그, `python -m promo status` |

같은 글이 두 번 올라가지 않게, "올라갔는지 모르는" 채널은 자동으로 다시 올리지 않습니다(❓).
분명히 실패한 채널(❌)만 다음 실행 때 다시 시도합니다(글 하나에 채널당 3번까지).

## PC 두 대에서 쓰기

실행 전에 GitHub 에서 받고, 끝나면 사진(`media/`)과 글 기록(`data/`)을 올립니다. 한쪽이 올린 글을 다른 쪽이 또 올리지 않습니다.
사진 원본(`photos/`)과 로그인 상태는 PC 마다 따로입니다 — 사진은 한 PC 에만 넣어도 됩니다.

## 테스트

```
pip install -r requirements-dev.txt
python -m pytest
```

실제 계정·키 없이 돕니다(Claude·인스타그램·네이버·티스토리·git 모두 가짜로 대신).
