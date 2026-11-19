# 가게 홍보 글 자동 발행 (shop-promo)

카페 한 곳의 홍보 글을 네이버 블로그·티스토리·인스타그램에 자동으로 올린다. 사용자가 정한 것(2026-11-12):
- 블로그는 **네이버 + 티스토리 둘 다**, 글은 **가게 정보만으로 완전 자동**, **확인 없이 바로 발행**, 코드는 새 저장소.
- 가게는 **카페**. 글 형식을 **4가지쯤으로 돌려야** 한다("하루는 오늘의 추천 메뉴, 다른 하루는 감성적이거나 공감할 문구 …
  다양성도 생기고 보는 사람도 안 지루하게").

사용자는 회사 PC·집 PC·휴대폰(클라우드 세션)에서 번갈아 작업한다. 답변·문구·주석은 한국어.
형제 프로젝트 stock-report 와 같은 습관을 따른다: 파이썬, 버전 고정 requirements, `.env`, 윈도우 작업 스케줄러, pytest.

- **돈이 들면 안 된다**(2026-11-16 "돈이 안 드는 방법 없나?" → "미리 써 두기"를 고름). 사용자는 Claude 구독과 API 가
  따로 결제된다는 것을 몰랐다. 기본은 `writer.source: stock`(글 창고). `api` 로 되돌리지 말 것.

- **1월부터 PC 를 못 쓴다 → 휴대폰으로만 운영**(2026-11-19). 그래서 실행은 **GitHub Actions**(`.github/workflows/post.yml`,
  매일 11:17 KST, `TZ: Asia/Seoul`)가 한다. 인스타그램은 거기서 완전 자동, 네이버·티스토리는 **반자동**(`mode: manual`, 기본):
  글·사진을 메일 한 통으로 보내고(`send_manual`, 상태 `sent`) 사용자가 앱에 붙여 넣어 발행한다(사용자가 고름).
  클라우드에서 네이버·티스토리 브라우저 자동화는 하지 않는다(해외 IP 로그인 차단·보안문자, 로그인을 되살릴 PC 없음).
  Windows 스케줄러·브라우저 방식(`publish`/`draft`)은 PC 가 생길 때를 위해 남겨 둔다.
- 비밀 값은 GitHub Secrets(`INSTAGRAM_ACCESS_TOKEN`, `SMTP_USER`, `SMTP_PASSWORD`, `EMAIL_TO`). 늘린 인스타그램 토큰은
  `data/instagram-token.enc`(openssl, 열쇠 = Secret 의 토큰)로 저장소에 둔다 — 평문으로 커밋하지 말 것.
- **사진은 사용자가 Claude 대화에 올린다**("사진 추가해 줘"). 받은 사진을 `photos/<태그>/<이름>.jpg` 로 두고
  `python -m promo photos` 를 돌려 `media/` 를 만든 뒤 `media/` 만 커밋·push(원본 `photos/` 는 gitignore — GPS).

## "글 창고 채워 줘"라고 하면 (가장 자주 올 요청)
1. `git pull` → `shop.yaml`(가게 정보)과 `media/*.json`(사진 목록·태그), 사진 자체(`media/*.jpg`, Read 로 본다)를 읽는다.
2. `python -m promo stock` 으로 남은 글과 형식별 개수를 보고, `data/posts/` 의 최근 글 제목과 겹치지 않게 쓴다.
3. 형식 4가지를 **골고루**(기본 두 달 치 = 26편: 형식마다 6~7편) 쓴다. pick 은 메뉴마다, feel 은 `THEMES`/`feel_themes`
   글감마다, story 는 strengths·story·intro, visit 는 mood·directions·hours·season(+이벤트).
   글쓴이 기준은 `promo/writer.py` 의 `SYSTEM` 과 `promo/topics.py` 의 형식별 `style` 그대로. 네이버·티스토리 글은 서로 다르게.
   사진은 그 글에 맞는 것으로 `media` 파일 이름을 적는다(추천 메뉴 글은 그 메뉴 사진만, 사진 없으면 인스타그램에 못 올라감).
4. 파일은 `drafts/<날짜>-<번호>-<형식>.json` (모양은 `promo/stock.py` 맨 위). `stock.write_entry` 를 써도 된다.
5. `python -m promo stock` 이 전부 ✅ 일 때까지 고친다(발행 전 검사와 같은 검사) → 커밋·push.

## 구조
- `promo/stock.py` — **글 창고**(`drafts/*.json`). 로테이션이 고른 (형식·주제·항목)과 가장 가까운 글을 꺼내고, 꺼낼 때
  guard 로 다시 검사한다(걸리면 건너뜀). 쓴 글은 지운다. 3편 이하면 메일(`report.notice`).
- `shop.yaml` — 가게 정보 + 설정(사용자가 채운다). 비밀 값은 `.env`.
- `promo/config.py` — 읽기·검증. 잘못된 곳은 `ConfigError`(사용자가 읽는 한국어 문장).
- `promo/topics.py` — **글 형식 → 주제 → 항목** 고르기. 형식 4가지(`FORMATS`: pick 추천 메뉴 / feel 감성 / story 이야기 /
  visit 안내)를 가장 오래 안 쓴 순으로 돌린다. 감성 글의 글감은 `THEMES`(숫자 넣지 말 것). 새 이벤트는 차례를 건너뛰어 먼저.
- `promo/photos.py` — `photos/`(원본, **이 PC 에만**, gitignore) → `media/<해시>.jpg + .json`(공개, 커밋). 사진 목록은
  `media/` 에서 읽는다(원본 없는 PC 도 같은 사진을 쓴다). 뺀 사진은 `<해시>.removed`.
- `promo/writer.py` — (`source: api` 일 때만) Claude 로 초안(`Draft`, 구조화 출력). 한 요청에 세 채널 글을 같이 받는다. `SYSTEM` 이 글쓴이 안내.
- `promo/guard.py` — **발행 전 검사**. 가게 정보에 없는 숫자·할인/이벤트 말·후기 말투·금지 표현·모양. 걸리면 고쳐 쓰게(2번) 하고 끝내 안 되면 안 올린다.
- `promo/render.py` — 채널별 조립. **주소·영업시간·전화는 AI 가 안 쓰고 여기서 shop.yaml 값을 붙인다.**
- `promo/channels/instagram.py` — 공식 API(graph.instagram.com). 토큰은 알아서 늘려 `.tokens/` 에.
- `promo/channels/naver.py`, `tistory.py` — 브라우저(playwright) 조종. 맨 위 `SEL` 이 선택자.
- `promo/pipeline.py` — 한 번의 실행(`run`)과 미리보기. 밖으로 나가는 일은 `Deps` 에 모았다(테스트에서 `FakeDeps`).
- `promo/store.py` — 글 기록 `data/posts/<id>.json`(글마다 파일 하나 — PC 두 대가 git 으로 안 부딪히게).
- `promo/gitsync.py` — 실행 전 pull, 끝나고 `media/`·`data/` 만 push. 사진 공개 주소(raw.githubusercontent.com)도 여기서.
- `scripts/register_task.ps1` — 윈도우 작업 스케줄러 등록(**UTF-8 BOM + CRLF** — PowerShell 5.1 은 BOM 없으면 한글이 깨진다).

## 꼭 지킬 것
- **같은 글을 두 번 올리지 않는다.** 올리기 직전에 채널을 `attempting` 으로 저장한다. 올리다 죽었거나 발행 버튼을 누른 뒤
  결과를 못 봤으면(`PublishError(sent_maybe=True)`) `attempting` 으로 남기고 **자동 재시도하지 않는다**(사람이 `promo mark`).
  분명히 안 올라간 실패(`failed`)만 다시 시도(채널당 3번). 이 구분을 흐리지 말 것.
- **브라우저 코드에서 `time.sleep` 금지 → `pause(scope, 초)`.** sleep 동안에는 playwright 가 브라우저 소식을 처리하지 않아
  화면은 넘어갔는데 `page.url` 이 옛 주소로 남는다(실제로 났다 — 발행됐는데 "주소로 안 넘어갔다"고 판정).
- **네이버·티스토리 선택자는 실제 사이트에서 검증되지 않았다.** `tests/fake_sites.py` 는 우리가 아는 구조로 만든 가짜라
  흐름만 검증한다. 실제 계정으로 돌려 보고 고친 선택자는 `SEL` 에 반영하고, 가짜 화면도 실제 구조에 맞춰 고칠 것.
- **하지 않는 것:** 자동 로그인, 보안문자 풀기, 자동화 흔적 숨기기(stealth). 막히면 멈추고 알린다. 비밀번호는 저장하지 않는다.
- **손님 후기인 척하는 글을 만들지 말 것.** 화자는 가게다. 대신 홍보해 주는 계정이면 `ad_notice`(광고 표시).
- **사진 원본·`.env`·`.tokens/`·`.browser/` 는 커밋하지 않는다**(저장소가 공개다 — 인스타그램이 사진을 공개 주소에서 가져간다).
- 주소·가격 같은 사실을 AI 에게 맡기는 쪽으로 바꾸지 말 것. guard 는 그물이지 보증이 아니다.
- 글쓰기 모델 기본값은 `claude-opus-5-5`(effort medium, 거절 시 서버 측 fallback). 이 모델은 `thinking`·`temperature` 를
  보내면 400 이다. 검사에 걸려 다시 쓸 때는 대화를 이어 붙이지 않고 **새 요청 하나**로 보낸다(생각 블록 되돌리기 규칙을 피함).
- `git push` 는 `media/`·`data/` 만 커밋한다(사용자가 고치던 `shop.yaml` 을 건드리지 않게). 사진은 발행 전에, 기록은 다 올린 뒤에.

## 아직 안 된 것 / 다음 할 일
- 실제 네이버·티스토리에서 첫 발행 확인(사용자 PC 필요). `mode: draft` 로 먼저.
- 티스토리 사진은 공개 주소(`<img src>`)로 넣는다. 저장소가 비공개면 사진 없이 올라간다.
- 실패 알림은 메일뿐(카카오톡은 stock-report 의 `send_kakao.py` 를 가져오면 된다).
- 인스타그램 스토리·릴스, 네이버 플레이스 소식은 안 한다.

## 테스트
- `pip install -r requirements-dev.txt` → `python -m pytest` (40초쯤). 실제 계정·키 없이 돈다.
- 브라우저: 클라우드 세션은 `/opt/pw-browsers` 의 크로미움, 그 밖에는 `CHROME_PATH` 또는 `python -m playwright install chromium`.
- **기능을 고치면 판정(assert)을 더하고, 일부러 망가뜨려서 테스트가 잡는지 볼 것.** 되돌릴 때 `git checkout` 을 쓰지 말고
  파일을 복사해 두었다가 되돌린다(커밋 안 한 작업이 같이 날아간다).
- playwright 는 한 스레드에 하나만 돈다. 테스트에서 `Browser` 를 따로 띄울 땐 `in_thread`.
